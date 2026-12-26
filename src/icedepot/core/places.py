# SPDX-License-Identifier: Apache-2.0
"""Where an archived file is shown (specs/move-files).

The person sees one path of folders. The catalog, the manifests and the move records hold it in
two parts: its first name, which they call the collection, and the rest, the path in it.

A file has the path it was archived from, which never changes, and a place in the Folders page:
a collection and a path in it. The two are the same until the file is moved. Places can come
from the bucket (move records, catalog snapshots), so each one is checked before it is used.
"""

from __future__ import annotations

# As long as an S3 key can be: every path that was archived fits.
MAX_PLACE_BYTES = 1024


def join(collection: str, rel_path: str) -> str:
    return f"{collection}/{rel_path}" if rel_path else collection


def below(path: str) -> tuple[str, str | bytes]:
    """The bounds of the paths below the folder ``path`` of a collection: from the first one up
    to, not including, the second. SQLite finds them with an index, also among many files."""
    # "0" comes right after "/". An empty blob comes after every text.
    return (f"{path}/", f"{path}0") if path else ("", b"")


def is_folder(collection: object, path: object) -> bool:
    """Whether a folder can be shown there; an empty path is the collection itself."""
    return is_place(collection, collection if path == "" else path)


def is_place(collection: object, rel_path: object) -> bool:
    """Whether a file can be shown there: named folders only, with no way out of them."""
    if not isinstance(collection, str) or not isinstance(rel_path, str) or "/" in collection:
        return False
    whole = f"{collection}/{rel_path}"
    if any(part in ("", ".", "..") for part in whole.split("/")) or "\0" in whole:
        return False
    try:
        return len(whole.encode("utf-8")) <= MAX_PLACE_BYTES
    except UnicodeEncodeError:
        return False
