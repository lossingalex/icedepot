# SPDX-License-Identifier: Apache-2.0
"""Share links: a time-limited web link to one restored file or one preview (SPEC 4.4).

A link is an S3 presigned GET URL. It is signed with its own short ``IceDepotUser`` session,
made for that link only, whose session policy allows nothing but reading that one object of
the person's own bucket. The URL therefore carries that session's access key ID and session
token, never a secret key, and it stops working when the session ends.

What can be shared:

- the original of an archived file, only while its temporary restored copy is ready (an object
  still in Deep Archive cannot be read, so a link to it would only give an error);
- the largest preview of an archived file (video clip, photo preview, poster or thumbnail),
  always, since previews stay in normal S3 storage.

The link lasts the hours asked for (1 to 12), cut short when the role allows shorter sessions
(stacks made before this change allow 1 hour) or when the restored copy expires first. The
real end time is returned, so the person is never told a link lasts longer than it does.

Nothing is written to the bucket or the catalog, and the link is never stored or logged.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import auth, previews, storage
from icedepot.core.catalog import STATUS_VERIFIED, Catalog

MIN_HOURS = 1
MAX_HOURS = 12
DEFAULT_HOURS = 12
# The role allows 12-hour sessions from this change on. A stack made before allows 1 hour, and
# so does an AWS session that is itself a role session (role chaining).
FALLBACK_SECONDS = 3600
# A restored copy that ends sooner than this is not worth a link.
MIN_LINK_SECONDS = 5 * 60
LINK_SESSION_NAME = "icedepot-share"

ORIGINAL = "original"

# Restored copies can be read; anything else in these classes cannot until it is restored.
_COLD_CLASSES = frozenset({"DEEP_ARCHIVE", "GLACIER"})
_PRESIGN_CONFIG = Config(signature_version="s3v4", s3={"addressing_style": "virtual"})

Now = Callable[[], datetime]


class ShareError(Exception):
    """No link can be made; the text says why."""


class NotSignedIn(ShareError):
    """No sign-in to make the link with."""


class NotArchived(ShareError):
    """The key is not an archived file of the signed-in bucket."""


class NoPreview(ShareError):
    """The file has no thumbnail or preview to share."""


class NotRestored(ShareError):
    """The original is in Deep Archive and has no ready restored copy."""


class StillRestoring(NotRestored):
    """A restore of the original was asked for and is not finished yet."""


class Refused(ShareError):
    """AWS refused or could not be reached."""


@dataclass(frozen=True)
class ShareLink:
    """A link that was made. ``url`` is shown to the person once and never stored."""

    key: str
    what: str
    name: str
    asked_hours: int
    expires_at: datetime
    url: str = field(repr=False)
    # Why the link ends before the hours asked for: "role" (the role allows shorter sessions)
    # or "restore" (the restored copy expires first). None when it lasts as asked.
    shortened_by: str | None = None

    @property
    def is_original(self) -> bool:
        return self.what == ORIGINAL


def check_hours(hours: int) -> int:
    """The hours asked for, between 1 and 12. Raises ShareError otherwise."""
    if not MIN_HOURS <= hours <= MAX_HOURS:
        raise ShareError(f"A link lasts {MIN_HOURS} to {MAX_HOURS} hours, not {hours}.")
    return hours


def restored_until(head: dict[str, Any]) -> datetime | None:
    """When the ready restored copy of an object expires, from its HeadObject answer.

    None when no restore was asked for. Raises StillRestoring while one is in progress.
    """
    restore = str(head.get("Restore") or "")
    if not restore:
        return None
    if 'ongoing-request="true"' in restore:
        raise StillRestoring(
            "This file is still being restored. A link can be made once its restore is done."
        )
    marker = 'expiry-date="'
    start = restore.find(marker)
    if start < 0:
        return None
    end = restore.find('"', start + len(marker))
    try:
        expires = parsedate_to_datetime(restore[start + len(marker) : end])
    except (TypeError, ValueError):
        return None
    if expires.tzinfo is None:  # a date without a zone is UTC in S3's answers
        return datetime.combine(expires.date(), expires.time(), UTC)
    return expires.astimezone(UTC)


def content_disposition(name: str, *, attachment: bool) -> str:
    """A Content-Disposition value that keeps a non-ASCII file name (RFC 6266 and 5987)."""
    fallback = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in name)
    kind = "attachment" if attachment else "inline"
    return f"{kind}; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


def session_policy(bucket: str, key: str, account_id: str) -> str:
    """A session policy that allows reading this one object of this account's bucket only."""
    return json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "s3:GetObject",
                    "Resource": f"arn:aws:s3:::{bucket}/{key}",
                    "Condition": {"StringEquals": {"aws:ResourceAccount": account_id}},
                }
            ],
        },
        separators=(",", ":"),
    )


def _error_code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def link_session(
    connection: auth.Connection, bucket: str, key: str, seconds: int
) -> tuple[boto3.Session, datetime, bool]:
    """A new IceDepotUser session that can only read ``key``, and when it ends.

    Asks for ``seconds``; when the role or the sign-in allows less, asks again for one hour.
    The third value says whether it was cut to that. Raises NotSignedIn or Refused.
    """
    if connection.sign_in_session is None or connection.identity is None:
        raise NotSignedIn("Not signed in. Sign in with aws login and try again.")
    account = connection.identity.account_id
    sts = connection.sign_in_client("sts")
    policy = session_policy(bucket, key, account)
    shortened = False
    try:
        try:
            answer = sts.assume_role(
                RoleArn=auth.role_arn(account),
                RoleSessionName=LINK_SESSION_NAME,
                DurationSeconds=seconds,
                Policy=policy,
            )
        except ClientError as error:
            if _error_code(error) != "ValidationError" or seconds <= FALLBACK_SECONDS:
                raise
            shortened = True
            answer = sts.assume_role(
                RoleArn=auth.role_arn(account),
                RoleSessionName=LINK_SESSION_NAME,
                DurationSeconds=FALLBACK_SECONDS,
                Policy=policy,
            )
    except ClientError as error:
        raise Refused(f"AWS refused a session for the link ({_error_code(error)}).") from None
    except BotoCoreError as error:
        raise Refused(f"AWS could not be reached ({type(error).__name__}).") from None
    credentials = answer["Credentials"]
    expires = credentials["Expiration"]
    if not isinstance(expires, datetime):
        expires = datetime.fromisoformat(str(expires))
    session = boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
        region_name=connection.region,
    )
    return session, expires.astimezone(UTC), shortened


def _archived(catalog: Catalog, key: str, bucket: str) -> Any:
    found = catalog.object_by_key(key, bucket)
    if found is None or found.status != STATUS_VERIFIED:
        raise NotArchived(f"{key} is not an archived file of the bucket {bucket}.")
    return found


def _head(s3: Any, bucket: str, key: str) -> dict[str, Any]:
    try:
        return dict(s3.head_object(Bucket=bucket, Key=key))
    except ClientError as error:
        code = _error_code(error)
        if code in ("404", "NoSuchKey", "NotFound"):
            raise NotArchived(f"{key} is not in the bucket {bucket}.") from None
        raise Refused(f"S3 refused to read {key} ({code or 'error'}).") from None
    except BotoCoreError as error:
        raise Refused(f"S3 could not be reached ({type(error).__name__}).") from None


def make_link(
    catalog: Catalog,
    connection: auth.Connection,
    key: str,
    *,
    hours: int = DEFAULT_HOURS,
    preview: bool = False,
    now: Now = lambda: datetime.now(UTC),
) -> ShareLink:
    """A link to the archived file at ``key`` (its restored original, or its preview).

    Reads only: one HeadObject, one AssumeRole. Raises ShareError (or a subclass) with a
    message that says what to do.
    """
    check_hours(hours)
    bucket = connection.bucket
    if connection.state is not auth.SignIn.READY or bucket is None:
        raise NotSignedIn("Not signed in. Sign in with aws login and try again.")
    archived = _archived(catalog, key, bucket)
    name = archived.rel_path.rsplit("/", 1)[-1]
    s3 = connection.client("s3")
    restored: datetime | None = None
    if preview:
        variant = previews.best_variant(catalog, archived.id)
        if variant is None:
            raise NoPreview(f"{key} has no thumbnail or preview to share.")
        target = storage.thumbnail_key(archived.sha256, variant)
        recorded = {thumb.variant: thumb.key for thumb in catalog.thumbs_for(archived.id)}
        if recorded.get(variant) != target:
            raise NoPreview(f"The catalog records an unexpected key for this {variant}.")
        _head(s3, bucket, target)
        what = variant
        stem = name.rsplit(".", 1)[0] if "." in name else name
        file_name = f"{stem} ({variant}).{storage.thumbnail_extension(variant)}"
    else:
        target = archived.key
        head = _head(s3, bucket, target)
        restored = restored_until(head)
        if head.get("StorageClass") in _COLD_CLASSES and restored is None:
            raise NotRestored(
                f"{key} is in Deep Archive. Restore it first, then make the link, "
                "or share its preview instead."
            )
        what = ORIGINAL
        file_name = name

    start = now()
    session, session_end, cut_by_role = link_session(connection, bucket, target, hours * 3600)
    ends = [(start + timedelta(hours=hours), None), (session_end, "role" if cut_by_role else None)]
    if restored is not None:
        ends.append((restored, "restore"))
    expires_at, reason = min(ends, key=lambda end: end[0])
    seconds = int((expires_at - start).total_seconds())
    if seconds < MIN_LINK_SECONDS:
        raise NotRestored(
            f"The restored copy of {key} expires in under {MIN_LINK_SECONDS // 60} minutes. "
            "Restore it again to share it."
        )
    client = session.client("s3", region_name=connection.region, config=_PRESIGN_CONFIG)
    url = client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "Key": target,
            "ResponseContentDisposition": content_disposition(
                file_name, attachment=what == ORIGINAL
            ),
        },
        ExpiresIn=seconds,
    )
    return ShareLink(
        key=key,
        what=what,
        name=file_name,
        asked_hours=hours,
        expires_at=expires_at,
        url=url,
        shortened_by=reason,
    )


def shortened_text(link: ShareLink) -> str | None:
    """Why a link ends before the hours asked for, or None."""
    if link.shortened_by == "restore":
        return "It ends sooner than asked because the restored copy expires then."
    if link.shortened_by == "role":
        return (
            "It ends sooner than asked because your AWS setup or sign-in allows links of "
            "1 hour. Updating the setup stack allows up to 12 hours."
        )
    return None


COST_TEXT = (
    "Anyone with the link can download the file until it ends. Downloads count toward the "
    "free 100 GB per month of data sent out of AWS (for the whole account), then cost about "
    "$0.09 per GB."
)


def end_text(link: ShareLink, now: datetime | None = None) -> str:
    """``It works until 2026-12-18 07:12 (this computer's time), about 12 hours from now.``"""
    now = now or datetime.now(UTC)
    local = link.expires_at.astimezone()
    minutes = max(0, round((link.expires_at - now).total_seconds() / 60))
    left = (
        f"{minutes} minutes"
        if minutes < 90
        else f"{round(minutes / 60)} hour{'s' if round(minutes / 60) != 1 else ''}"
    )
    return f"It works until {local:%Y-%m-%d %H:%M} (this computer's time), about {left} from now."
