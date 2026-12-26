# SPDX-License-Identifier: Apache-2.0
"""A small catalog to browse: made-up files, no AWS (specs/archive-browsing)."""

from __future__ import annotations

import hashlib
from datetime import datetime

from icedepot.core import catalog, media

BUCKET = "icedepot-123456789012-eu-west-3"
OTHER_BUCKET = "icedepot-123456789012-us-east-1"
COLLECTION = "photos-2019"


def sha(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def local_ns(text: str) -> int:
    """Nanoseconds since the epoch of a local time written YYYY-MM-DDTHH:MM:SS."""
    return int(datetime.fromisoformat(text).timestamp()) * 1_000_000_000


def add(
    cat: catalog.Catalog,
    rel_path: str,
    *,
    collection: str = COLLECTION,
    bucket: str = BUCKET,
    size: int = 1000,
    captured_at: str | None = None,
    kind: str | None = None,
    mtime: str = "2020-01-15T12:00:00",
    variants: tuple[str, ...] = (),
    status: str = catalog.STATUS_VERIFIED,
    duration_s: float | None = None,
    key: str | None = None,
) -> str:
    """Record one archived file; its SHA-256."""
    digest = sha(f"{bucket}/{collection}/{rel_path}")
    found = cat.add_object(
        bucket=bucket,
        key=key or f"data/{collection}/{rel_path}",
        collection=collection,
        rel_path=rel_path,
        size=size,
        sha256=digest,
        mtime_ns=local_ns(mtime),
        status=status,
    )
    if kind or captured_at or duration_s is not None:
        cat.set_media(
            found.id,
            media.Media(
                kind=kind or media.kind_of(rel_path),
                captured_at=captured_at,
                duration_s=duration_s,
            ),
        )
    for variant in variants:
        cat.add_thumb(found.id, variant, f"_thumbs/{digest[:2]}/{digest}/{variant}", 10)
    return digest


def sample(cat: catalog.Catalog) -> dict[str, str]:
    """A batch in BUCKET with nested folders, photos, a video and a text file; SHA-256 by path.

    Its previews are those of earlier versions (``p1600`` and the 10-second ``clip480``): an
    archive keeps them beside the smaller ones made now.
    """
    cat.start_batch("b1", "Pictures/photos-2019", COLLECTION, bucket=BUCKET)
    return {
        "Koh Samui/IMG_1.jpg": add(
            cat,
            "Koh Samui/IMG_1.jpg",
            captured_at="2019-07-02T10:00:00",
            kind=media.PHOTO,
            variants=(media.GRID, media.P1600),
        ),
        "Koh Samui/beach/IMG_2.jpg": add(
            cat,
            "Koh Samui/beach/IMG_2.jpg",
            size=2000,
            captured_at="2019-07-20T09:00:00",
            kind=media.PHOTO,
            variants=(media.GRID,),
        ),
        "clip.mp4": add(
            cat,
            "clip.mp4",
            size=5000,
            captured_at="2021-03-05T18:00:00",
            kind=media.VIDEO,
            variants=(media.GRID, media.POSTER, media.CLIP_10S),
        ),
        "notes.txt": add(cat, "notes.txt", size=10, mtime="2019-07-25T08:00:00"),
    }


def many_rows(cat: catalog.Catalog) -> None:
    """For a test that adds hundreds of files: do not wait for the disk after each of them.

    The rows are the same. Only a power cut during the test could tell the difference, and on
    a slow disk (GitHub's Windows machines) the waits were most of the test time.
    """
    cat._db.execute("PRAGMA synchronous = OFF")


def swapped_ids(cat: catalog.Catalog, bucket: str, one: int, two: int) -> catalog.Catalog:
    """``bucket``'s records as another computer may hold them: ``one`` and ``two`` swap ids."""
    copy = cat.bucket_copy(bucket)
    db = copy._db
    db.execute("PRAGMA foreign_keys = OFF")
    tables = [
        name
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if "object_id" in [row[1] for row in db.execute(f"PRAGMA table_info({name})")]
    ]
    for old, new in ((one, -1), (two, one), (-1, two)):
        db.execute("UPDATE objects SET id = ? WHERE id = ?", (new, old))
        for table in tables:
            db.execute(f"UPDATE {table} SET object_id = ? WHERE object_id = ?", (new, old))  # noqa: S608
    db.commit()
    db.execute("PRAGMA foreign_keys = ON")
    return copy
