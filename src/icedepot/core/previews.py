# SPDX-License-Identifier: Apache-2.0
"""Thumbnails and previews of archived files, seen without a restore (SPEC 5.2).

The catalog says which variants a file's content has and in which bucket. ``fetch`` returns a
local copy from the cache in the app data folder, downloading it from ``_thumbs/`` the first
time. Nothing is ever read under ``data/`` and no restore is ever requested.

A download goes to a private temporary folder inside the cache, then is linked into place in
one step, so a stopped download never leaves a partial copy in use. Nothing is deleted, moved
or renamed here (safety rule 2): the temporary folder is IceDepot's own and goes away by itself.
``core/preview_cache.py`` keeps the cache within its size limit.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import media, preview_cache, storage
from icedepot.core.catalog import Catalog

# Larger than any thumbnail or clip IceDepot makes: a bigger object is not what it stored.
MAX_BYTES = 2 * media.CLIP_MAX_BYTES
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

# The largest variant first: what a viewer shows when it can. One order serves every kind
# (a photo or PDF has no clip, a video no photo preview), so a file with no media record, as a
# rebuild can leave one, still gets its largest variant.
LARGEST_FIRST = (*media.CLIPS, *media.PHOTO_PREVIEWS, media.POSTER, media.GRID)

S3ForBucket = Callable[[str], Any]


class PreviewError(Exception):
    """A thumbnail or preview cannot be shown; the text says why."""


class NotFound(PreviewError):
    """The catalog holds no such thumbnail or preview."""


class NotSignedIn(PreviewError):
    """The preview is not cached, and there is no sign-in to fetch it from the bucket."""


class OtherBucket(PreviewError):
    """The file is archived in another bucket than the one signed in to."""

    def __init__(self, bucket: str, signed_in: str | None) -> None:
        self.bucket = bucket
        where = f"the signed-in bucket {signed_in}" if signed_in else "no signed-in bucket"
        super().__init__(f"This file is archived in the bucket {bucket}, not in {where}.")


def cache_path(root: Path, sha256: str, variant: str, copy: int = 0) -> Path:
    """``<root>/<sha[0:2]>/<sha>/<variant>.<ext>``, as in the bucket's ``_thumbs/``.

    ``copy`` 1, 2... give ``<variant>.<copy>.<ext>``: where a new copy goes when an earlier one
    has the wrong size (a copy that stopped part way is left where it is, never replaced).
    """
    name = preview_cache.copy_name(variant, copy)
    base = os.path.normpath(root)
    full = os.path.normpath(os.path.join(base, sha256[:2], sha256, name))
    # valid() already allows only hex names; this keeps any other name inside the cache.
    if not full.startswith(base + os.sep):
        raise NotFound(f"IceDepot makes no {variant!r} for {sha256!r}.")
    return Path(full)


def valid(sha256: str, variant: str) -> bool:
    """A SHA-256 of 64 lower-case hex characters and a variant IceDepot makes."""
    return bool(_SHA256.match(sha256)) and variant in media.VARIANTS


def content_type(variant: str) -> str:
    return storage.thumbnail_type(variant)


def best_variant(catalog: Catalog, object_id: int) -> str | None:
    """The largest variant recorded for an object, or None when it has none."""
    recorded = {thumb.variant for thumb in catalog.thumbs_for(object_id)}
    return next((variant for variant in LARGEST_FIRST if variant in recorded), None)


def fetch(
    catalog: Catalog,
    sha256: str,
    variant: str,
    *,
    s3_for: S3ForBucket,
    root: Path | None = None,
    saved: Callable[[int], None] | None = None,
) -> Path:
    """A local copy of a thumbnail or preview of the content ``sha256``.

    The cache is used when it holds the file with the size the catalog records: then
    ``s3_for`` is not called. Otherwise
    ``s3_for(bucket)`` gives an S3 client for the object's bucket (or raises OtherBucket),
    and the file is downloaded from ``_thumbs/``; ``saved`` is then told its size.
    Raises NotFound or PreviewError.
    """
    if not valid(sha256, variant):
        raise NotFound(f"IceDepot makes no {variant!r} for {sha256!r}.")
    found = catalog.stored_thumb(sha256, variant)
    if found is None:
        raise NotFound(f"The catalog holds no {variant} for this file.")
    root = root or preview_cache.cache_root()
    bucket, thumb = found
    target: Path | None = None
    for copy in range(preview_cache.CACHE_COPIES):
        path = cache_path(root, sha256, variant, copy)
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            # A later copy may still be good: an earlier, damaged one was removed to make room.
            target = target or path
            continue
        except OSError:
            continue
        # A copy that does not have the recorded size was not written in full: skip it.
        if path.is_file() and (thumb.bytes <= 0 or size == thumb.bytes):
            if preview_cache.mark_used(path):
                return path
            target = target or path  # removed to make room just now
    if target is None:
        raise PreviewError(f"The preview cache holds only damaged copies of this {variant}.")
    if bucket is None:
        raise PreviewError("The catalog does not say which bucket holds this file.")
    if thumb.key != storage.thumbnail_key(sha256, variant):
        raise PreviewError(f"The catalog records an unexpected key for this {variant}.")
    download(s3_for(bucket), bucket, thumb.key, target, size=thumb.bytes or None)
    if saved is not None:
        with suppress(OSError):
            saved(target.stat().st_size)
    return target


def download(s3: Any, bucket: str, key: str, target: Path, *, size: int | None = None) -> None:
    """Download ``_thumbs/`` object ``key`` to ``target``, which appears only when complete.

    With ``size``, an object of another size is refused: it is not what the catalog records.
    """
    if not key.startswith(storage.THUMBS_PREFIX):
        raise PreviewError(f"{key} is not a thumbnail or preview.")
    with _temporary_folder(target.parent) as folder:
        part = Path(folder) / target.name
        try:
            response = s3.get_object(Bucket=bucket, Key=key)
            with part.open("xb") as handle:
                copied = _copy(response["Body"], handle)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404"):
                raise NotFound(f"{key} is not in the bucket {bucket}.") from None
            raise PreviewError(f"S3 refused to send {key} ({code or 'error'}).") from None
        except BotoCoreError as error:
            raise PreviewError(f"S3 could not be reached ({error}).") from None
        if copied == 0:
            raise PreviewError(f"{key} is empty in the bucket.")
        if size is not None and copied != size:
            raise PreviewError(
                f"{key} holds {copied} bytes in the bucket, not the {size} the catalog records."
            )
        _place(part, target)


def _temporary_folder(parent: Path) -> tempfile.TemporaryDirectory[str]:
    """A temporary folder in ``parent``, which is made first. When room is made at the same
    moment, the still empty ``parent`` may go away in between: then both are made again."""
    problem: OSError | None = None
    for _ in range(10):
        try:
            parent.mkdir(parents=True, exist_ok=True)
            return tempfile.TemporaryDirectory(prefix=".download-", dir=parent)
        except OSError as error:
            problem = error
    raise PreviewError(f"The folder {parent} cannot be made ({problem}).")


def _copy(body: Any, handle: Any) -> int:
    copied = 0
    while chunk := body.read(1024 * 1024):
        copied += len(chunk)
        if copied > MAX_BYTES:
            raise PreviewError("The object is larger than any preview IceDepot makes.")
        handle.write(chunk)
    return copied


def _place(part: Path, target: Path) -> None:
    """Put the complete download at ``target`` in one step, never replacing a file there."""
    try:
        os.link(part, target)
    except FileExistsError:
        return  # another request cached it first: same content (same key)
    except OSError:
        # No hard links on this file system: copy, still never replacing a file.
        try:
            with part.open("rb") as source, target.open("xb") as copy:
                shutil.copyfileobj(source, copy)
        except FileExistsError:
            return
