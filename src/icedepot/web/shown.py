# SPDX-License-Identifier: Apache-2.0
"""Which file a page showed, carried by its forms (specs/archive-browsing).

A sync can replace the catalog's records, and their ids, with another computer's while a page
is open: the same id can then be another file. So a form never names a file by its id. It
carries what the page showed (the key, the SHA-256 and the size, and the bucket when the page
knows it), and the file is looked up again by its key and must still have that content.
"""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import parse_qs, urlencode

from icedepot.core import browse
from icedepot.core.catalog import ArchivedObject, Catalog
from icedepot.web.file import object_id

Lookup = Callable[[Catalog], ArchivedObject | None]

FILE_FIELD = "file"


def reference(file: ArchivedObject | browse.Item) -> str:
    """The form value for ``file``: percent-encoded, so any file name survives the form."""
    bucket = file.bucket if isinstance(file, ArchivedObject) else None
    return urlencode(
        {"bucket": bucket or "", "key": file.key, "sha256": file.sha256, "size": file.size}
    )


def by_id(text: str) -> Lookup:
    """The file a link names, only to show it: a sync can give its id to another file."""
    number = object_id(text)
    return lambda cat: None if number is None else cat.object_by_id(number)


def by_form(fields: dict[str, str]) -> Lookup:
    """The file a form was shown for, while the catalog still records it with that content."""
    return lambda cat: find(cat, fields.get(FILE_FIELD))


def find(cat: Catalog, text: str | None, bucket: str | None = None) -> ArchivedObject | None:
    """The catalog's record of the file a form names, or None when there is none any more.

    ``bucket`` is used when the reference names none.
    """
    try:
        fields = parse_qs(text or "", keep_blank_values=True, max_num_fields=4)
    except ValueError:
        return None
    key, sha256, size = ((fields.get(name) or [""])[0] for name in ("key", "sha256", "size"))
    found = cat.object_by_key(key, (fields.get("bucket") or [""])[0] or bucket)
    if found is None or found.sha256 != sha256 or str(found.size) != size:
        return None
    return found
