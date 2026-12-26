# SPDX-License-Identifier: Apache-2.0
"""Bucket health check: read-only checks of the archive bucket's settings (SPEC 4.6).

Every call here only reads configuration (Get, Head, List). Nothing is ever changed.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from typing import Any

from botocore.compat import XMLParseError
from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError

from icedepot.core import config

LIFECYCLE_RULE_IDS = frozenset(
    {
        "icedepot-abort-incomplete-uploads",
        "icedepot-noncurrent-data",
        "icedepot-noncurrent-thumbs",
        "icedepot-noncurrent-manifests",
        "icedepot-noncurrent-catalog",
        "icedepot-noncurrent-restores",
        "icedepot-noncurrent-readme",
        "icedepot-noncurrent-marker",
        "icedepot-expired-delete-markers",
    }
)
RESTORE_EVENTS = frozenset({"s3:ObjectRestore:Completed", "s3:ObjectRestore:*"})
_DENIED = frozenset({"AccessDenied", "AccessDeniedException", "403"})
OVERWRITE_TITLE = "Archived originals cannot be replaced"
UPDATE_STACK = (
    "Update the icedepot stack in CloudFormation with the latest template (Update, "
    '"Replace existing template", keep every parameter, and check that your browser did not change '
    "the user name), so S3 itself refuses to replace an archived file. IceDepot never replaces "
    "one either way."
)


class Status(Enum):
    OK = "OK"
    WARNING = "Warning"
    PROBLEM = "Problem"


@dataclass(frozen=True)
class Result:
    id: str
    title: str
    status: Status
    advice: str = ""


def has_problem(results: list[Result]) -> bool:
    return any(r.status is Status.PROBLEM for r in results)


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def _guard(check_id: str, title: str, run: Callable[[], Result]) -> Result:
    """Run one check; a denied or failed call becomes a Warning, so the others still run."""
    try:
        return run()
    except ClientError as error:
        code = _code(error)
        if code in _DENIED:
            reason = "IceDepot is not allowed to read this setting (access denied)."
        else:
            reason = f"AWS answered {code or 'an error'} when IceDepot read this setting."
        return Result(check_id, title, Status.WARNING, reason)
    except BotoCoreError as error:
        return Result(check_id, title, Status.WARNING, f"Could not check: {type(error).__name__}.")
    except (ResponseParserError, XMLParseError):  # such as the page of a hotel network
        return Result(check_id, title, Status.WARNING, "Could not check: the answer is not AWS's.")


def other_regions(s3: Any, owner: str, region: str) -> list[str]:
    """The other regions where this account has an archive bucket, by its name. Names only.

    Empty when the bucket of ``region`` exists too, or when the names cannot be listed (an
    older setup stack does not allow it).
    """
    prefix = f"icedepot-{owner}-"
    try:
        names = [str(item.get("Name", "")) for item in s3.list_buckets().get("Buckets", [])]
    except (ClientError, BotoCoreError):
        return []
    regions = sorted(
        name.removeprefix(prefix)
        for name in names
        if name.startswith(prefix) and config.is_region(name.removeprefix(prefix))
    )
    return [] if region in regions else regions


def _region_mismatch(regions: list[str], region: str) -> str:
    where = " and ".join(regions)
    intro = (
        f"Your archive is in {where}"
        if len(regions) == 1
        else f"Your archive buckets are in {where}"
    )
    return (
        f"{intro}, but IceDepot looks in {region}: the region saved in IceDepot or, when none "
        f"is saved, the default region of your AWS settings. "
        f"Run `icedepot setup aws --region {regions[0]}`, then check again."
    )


def _location(
    s3: Any, bucket: str, region: str, elsewhere: Callable[[], list[str]] = list
) -> Result:
    """``elsewhere`` gives the other regions with an archive bucket; asked only when needed."""
    title = "Bucket exists in the expected region"
    try:
        s3.head_bucket(Bucket=bucket)
    except ClientError as error:
        missing = _code(error) in {"404", "NoSuchBucket", "NotFound"}
        # S3 can also answer "access denied" for a bucket the setup stack never made.
        if (missing or _code(error) in _DENIED) and (regions := elsewhere()):
            return Result("bucket", title, Status.PROBLEM, _region_mismatch(regions, region))
        if missing:
            return Result(
                "bucket",
                title,
                Status.PROBLEM,
                f"No bucket named {bucket}. Deploy the IceDepot setup stack in {region}, "
                f"or run `icedepot setup aws --region <your region>` if it is elsewhere.",
            )
        raise
    found = s3.get_bucket_location(Bucket=bucket).get("LocationConstraint") or "us-east-1"
    if found != region:
        return Result(
            "bucket",
            title,
            Status.PROBLEM,
            f"The bucket is in {found}, but IceDepot looks in {region}. "
            f"Run `icedepot setup aws --region {found}`.",
        )
    return Result("bucket", title, Status.OK)


def _public_access(s3: Any, bucket: str) -> Result:
    title = "Public access is blocked"
    try:
        block = s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
    except ClientError as error:
        if _code(error) != "NoSuchPublicAccessBlockConfiguration":
            raise
        block = {}
    names = ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")
    if all(block.get(name) is True for name in names):
        return Result("public-access", title, Status.OK)
    return Result(
        "public-access",
        title,
        Status.PROBLEM,
        "Turn on all four Block Public Access settings for this bucket in the S3 console "
        "(Permissions tab). Your archive must never be public.",
    )


def _encryption(s3: Any, bucket: str) -> Result:
    title = "Default encryption is on"
    try:
        rules = s3.get_bucket_encryption(Bucket=bucket)["ServerSideEncryptionConfiguration"][
            "Rules"
        ]
    except ClientError as error:
        if _code(error) != "ServerSideEncryptionConfigurationNotFoundError":
            raise
        rules = []
    if any(r.get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm") for r in rules):
        return Result("encryption", title, Status.OK)
    return Result(
        "encryption",
        title,
        Status.PROBLEM,
        "Turn on default encryption (SSE-S3) in the bucket's Properties tab.",
    )


def _ownership(s3: Any, bucket: str) -> Result:
    title = "Object ownership is bucket owner enforced"
    try:
        rules = s3.get_bucket_ownership_controls(Bucket=bucket)["OwnershipControls"]["Rules"]
    except ClientError as error:
        if _code(error) != "OwnershipControlsNotFoundError":
            raise
        rules = []
    if any(r.get("ObjectOwnership") == "BucketOwnerEnforced" for r in rules):
        return Result("ownership", title, Status.OK)
    return Result(
        "ownership",
        title,
        Status.WARNING,
        'Set Object Ownership to "Bucket owner enforced" (ACLs disabled) in the Permissions tab.',
    )


def _versioning(s3: Any, bucket: str) -> Result:
    title = "Versioning is on"
    if s3.get_bucket_versioning(Bucket=bucket).get("Status") == "Enabled":
        return Result("versioning", title, Status.OK)
    return Result(
        "versioning",
        title,
        Status.PROBLEM,
        "Turn on Bucket Versioning in the Properties tab, so an overwrite or delete can be undone.",
    )


def _lifecycle(s3: Any, bucket: str) -> Result:
    title = "Lifecycle rules are in place"
    try:
        rules = s3.get_bucket_lifecycle_configuration(Bucket=bucket)["Rules"]
    except ClientError as error:
        if _code(error) != "NoSuchLifecycleConfiguration":
            raise
        rules = []
    enabled = {r.get("ID") for r in rules if r.get("Status") == "Enabled"}
    missing = sorted(LIFECYCLE_RULE_IDS - enabled)
    if not missing:
        return Result("lifecycle", title, Status.OK)
    return Result(
        "lifecycle",
        title,
        Status.WARNING,
        f"Missing or turned off: {', '.join(missing)}. Update the IceDepot setup stack "
        "to put them back.",
    )


def _restore_notification(s3: Any, bucket: str) -> Result:
    title = "Restore emails are set up"
    events = s3.get_bucket_notification_configuration(Bucket=bucket)
    for item in events.get("LambdaFunctionConfigurations", []):
        if RESTORE_EVENTS & set(item.get("Events", [])):
            return Result("restore-email", title, Status.OK)
    return Result(
        "restore-email",
        title,
        Status.WARNING,
        "The restore notification is missing, so you will get no email when a restore is ready. "
        "Update the IceDepot setup stack to put it back.",
    )


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _refuses_unconditional_writes(statement: Any, bucket: str) -> bool:
    """A Deny on s3:PutObject under data/ for requests without If-None-Match (setup stack)."""
    if not isinstance(statement, dict) or statement.get("Effect") != "Deny":
        return False
    actions = {str(a).lower() for a in _as_list(statement.get("Action", []))}
    if not actions & {"s3:putobject", "s3:*", "*"}:
        return False
    covers = (f":::{bucket}/data/*", f":::{bucket}/*")
    if not any(str(r).endswith(covers) for r in _as_list(statement.get("Resource", []))):
        return False
    condition = statement.get("Condition", {})
    if not isinstance(condition, dict):
        return False
    null = {str(k).lower(): v for k, v in condition.get("Null", {}).items()}
    return str(null.get("s3:if-none-match", "")).lower() == "true"


def _overwrite_protection(s3: Any, bucket: str) -> Result:
    try:
        text = s3.get_bucket_policy(Bucket=bucket)["Policy"]
    except ClientError as error:
        code = _code(error)
        if code == "NoSuchBucketPolicy":
            reason = "The bucket has no policy that refuses replacing archived files."
        elif code in _DENIED:
            reason = (
                "IceDepot is not allowed to read the bucket policy, "
                "so your setup may be older than this check."
            )
        else:
            raise
        return Result(
            "overwrite-protection", OVERWRITE_TITLE, Status.WARNING, f"{reason} {UPDATE_STACK}"
        )
    try:
        policy = json.loads(text)
    except ValueError:
        policy = {}
    statements = _as_list(policy.get("Statement", [])) if isinstance(policy, dict) else []
    if any(_refuses_unconditional_writes(s, bucket) for s in statements):
        return Result("overwrite-protection", OVERWRITE_TITLE, Status.OK)
    return Result(
        "overwrite-protection",
        OVERWRITE_TITLE,
        Status.WARNING,
        f"The bucket policy does not refuse replacing archived files. {UPDATE_STACK}",
    )


class _OwnedBucket:
    """Adds ExpectedBucketOwner to every S3 call, so a bucket of that name in another
    account (for example one created to catch IceDepot's traffic) is refused by S3."""

    def __init__(self, s3: Any, owner: str) -> None:
        self._s3 = s3
        self._owner = owner

    def __getattr__(self, name: str) -> Callable[..., Any]:
        call = getattr(self._s3, name)
        return lambda **kwargs: call(ExpectedBucketOwner=self._owner, **kwargs)


def check_bucket(s3: Any, bucket: str, region: str, owner: str) -> list[Result]:
    """Run every check, only on a bucket that belongs to the account `owner`.

    If the bucket is missing, only that result is returned.
    """
    account_s3 = s3  # listing bucket names takes no bucket owner
    s3 = _OwnedBucket(s3, owner)
    first = _guard(
        "bucket",
        "Bucket exists in the expected region",
        lambda: _location(s3, bucket, region, lambda: other_regions(account_s3, owner, region)),
    )
    if first.status is Status.PROBLEM:
        return [first]
    checks: list[tuple[str, str, Callable[[], Result]]] = [
        ("public-access", "Public access is blocked", lambda: _public_access(s3, bucket)),
        ("encryption", "Default encryption is on", lambda: _encryption(s3, bucket)),
        ("ownership", "Object ownership is bucket owner enforced", lambda: _ownership(s3, bucket)),
        ("versioning", "Versioning is on", lambda: _versioning(s3, bucket)),
        ("lifecycle", "Lifecycle rules are in place", lambda: _lifecycle(s3, bucket)),
        ("restore-email", "Restore emails are set up", lambda: _restore_notification(s3, bucket)),
        ("overwrite-protection", OVERWRITE_TITLE, lambda: _overwrite_protection(s3, bucket)),
    ]
    # The checks do not depend on each other: asked at the same time, they take as long as one.
    with ThreadPoolExecutor(len(checks), thread_name_prefix="icedepot-health") as pool:
        return [first, *pool.map(lambda check: _guard(*check), checks)]
