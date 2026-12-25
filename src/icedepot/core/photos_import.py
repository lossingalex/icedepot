# SPDX-License-Identifier: Apache-2.0
"""Apple Photos import: choose items, export a chunk, decide which go to the album (SPEC 5.4).

The Photos library sits behind the small ``PhotosLibrary`` interface; the osxphotos adapter is
``icedepot.integrations.apple_photos`` (macOS, optional extra). The export writes new copies
into a new chunk folder only. ``remove_staged_copies``, one of the two exceptions to
safety rule 2, removes those copies from that chunk folder once each is verified in the archive, and
nothing else. The only change made in Photos is adding archived items to the album
``ARCHIVED_ALBUM``, where the user deletes them; the originals in Photos are never touched.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Protocol

from icedepot.core import media
from icedepot.core.catalog import ArchivedObject, Catalog

ARCHIVED_ALBUM = "IceDepot: archived"
DEFAULT_COLLECTION = "apple-photos"
DEFAULT_CHUNK_GB = 5.0
GB = 1_000_000_000
# Room kept free on the staging disk beyond the chunk itself.
FREE_MARGIN = GB
STAGING_FOLDER = "photos-staging"
# How often each item failed, by its Photos uuid, in the app data folder.
FAILED_FILE = "photos-import-failed.json"
EDITED_SUFFIX = "_edited"
_LIBRARY_SUFFIXES = (".photoslibrary",)


class PhotosError(Exception):
    """The import cannot go on; the message says why. Nothing was changed."""


class ExportError(PhotosError):
    """One item could not be exported."""


@dataclass(frozen=True)
class PhotoItem:
    """One item of the Photos library. A Live Photo is one item (still and video), and so is
    a RAW+JPEG pair (``has_raw``). ``burst`` marks a burst whose other frames Photos keeps
    hidden: those frames cannot be exported with it, so the item is never imported."""

    uuid: str
    filename: str
    taken: datetime
    size: int
    live: bool = False
    edited: bool = False
    cloud_only: bool = False
    albums: tuple[str, ...] = ()
    has_raw: bool = False
    burst: bool = False


@dataclass(frozen=True)
class Album:
    name: str
    count: int


class PhotosLibrary(Protocol):
    """What the import needs from the Photos library."""

    def albums(self) -> list[Album]:
        """The albums, by name, with their number of items."""
        ...

    def items(self) -> list[PhotoItem]:
        """Every photo and video of the library."""
        ...

    def export(self, item: PhotoItem, folder: Path, stem: str, *, edited: bool) -> list[Path]:
        """Export ``item`` into ``folder`` as ``stem`` plus its extensions; the files written.

        Writes the original (downloaded from iCloud when needed), an XMP sidecar, the video of
        a Live Photo, the RAW file of a RAW+JPEG pair and the ``.AAE`` file of an edited item
        with the same stem, and with ``edited`` the edited version as
        ``stem + EDITED_SUFFIX``. Never replaces a file. Raises ExportError.
        """
        ...

    def add_to_album(self, uuids: Sequence[str], album: str) -> list[str]:
        """Add the items to ``album``, made when missing; the uuids that are not in it after.

        Raises PhotosError."""
        ...


@dataclass(frozen=True)
class Selection:
    """The filters of `icedepot photos import`; they combine. None or empty: no filter."""

    albums: tuple[str, ...] = ()
    start: date | None = None
    end: date | None = None
    older_than: int | None = None


def years_before(day: date, years: int) -> date:
    """``day`` ``years`` years earlier; 29 February becomes 28 February."""
    try:
        return date(day.year - years, day.month, day.day)
    except ValueError:
        return date(day.year - years, day.month, 28)


def select(
    items: Iterable[PhotoItem], selection: Selection, albums: Iterable[Album], today: date
) -> list[PhotoItem]:
    """The items matching ``selection``, not yet in ``ARCHIVED_ALBUM``, oldest first.

    Raises PhotosError for an album the library does not have, a negative number of years,
    or a start after the end.
    """
    known = {album.name for album in albums}
    missing = [name for name in selection.albums if name not in known]
    if missing:
        raise PhotosError(
            "The Photos library has no album named "
            + ", ".join(repr(name) for name in missing)
            + ". `icedepot photos albums` lists them."
        )
    if selection.older_than is not None and selection.older_than < 0:
        raise PhotosError("--older-than takes a number of years, 0 or more.")
    if selection.start and selection.end and selection.start > selection.end:
        raise PhotosError("--from is after --to: no item can match.")
    cutoff = None
    if selection.older_than is not None:
        cutoff = years_before(today, selection.older_than)
    wanted = set(selection.albums)
    chosen = []
    for item in items:
        day = item.taken.date()
        if ARCHIVED_ALBUM in item.albums:
            continue
        if wanted and not wanted.intersection(item.albums):
            continue
        if selection.start and day < selection.start:
            continue
        if selection.end and day > selection.end:
            continue
        if cutoff and day >= cutoff:
            continue
        chosen.append(item)
    return sorted(chosen, key=lambda item: (_utc(item.taken), item.uuid))


BURST_LEFT_OUT = "a burst with frames Photos keeps hidden, which the import cannot export"


def split_bursts(items: Sequence[PhotoItem]) -> tuple[list[PhotoItem], list[PhotoItem]]:
    """``items`` without the bursts whose other frames are hidden, and those bursts.

    Deleting a burst in Photos may remove its hidden frames, which the import cannot export,
    so a burst is never put in the album: it is not imported at all (else every later run
    would export it again first)."""
    kept = [item for item in items if not item.burst]
    bursts = [item for item in items if item.burst]
    return kept, bursts


def _utc(moment: datetime) -> datetime:
    """An aware time in UTC; a naive time is taken as UTC, only to sort."""
    if moment.tzinfo is None:
        return datetime.combine(moment.date(), moment.time(), tzinfo=UTC)
    return moment.astimezone(UTC)


def failed_last(items: Sequence[PhotoItem], failures: dict[str, int]) -> list[PhotoItem]:
    """``items`` in the same order, but those that failed before go last, by how often."""
    return sorted(items, key=lambda item: failures.get(item.uuid, 0))


def read_failures(folder: Path) -> dict[str, int]:
    """How often each item failed in earlier imports. A file that cannot be read is empty:
    it only sets the order."""
    try:
        data = json.loads((folder / FAILED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {uuid: count for uuid, count in data.items() if isinstance(count, int) and count > 0}


def save_failures(folder: Path, failed: Iterable[str], done: Iterable[str]) -> None:
    """Count one more failure for ``failed`` and forget ``done``. Raises OSError."""
    before = read_failures(folder)
    failures = dict(before)
    for uuid in failed:
        failures[uuid] = failures.get(uuid, 0) + 1
    for uuid in done:
        failures.pop(uuid, None)
    if failures != before:
        text = json.dumps(failures, indent=1, sort_keys=True) + "\n"
        (folder / FAILED_FILE).write_text(text, encoding="utf-8")


def take_chunk(items: Sequence[PhotoItem], max_bytes: int) -> list[PhotoItem]:
    """The first items up to ``max_bytes`` in all, and always at least one."""
    chunk: list[PhotoItem] = []
    total = 0
    for item in items:
        if chunk and total + item.size > max_bytes:
            break
        chunk.append(item)
        total += item.size
    return chunk


@dataclass(frozen=True)
class Summary:
    items: int
    size: int
    live: int
    cloud_only: int
    raw: int = 0  # RAW+JPEG pairs
    edited: int = 0


def summarize(items: Sequence[PhotoItem]) -> Summary:
    return Summary(
        items=len(items),
        size=sum(item.size for item in items),
        live=sum(1 for item in items if item.live),
        cloud_only=sum(1 for item in items if item.cloud_only),
        raw=sum(1 for item in items if item.has_raw),
        edited=sum(1 for item in items if item.edited),
    )


@dataclass(frozen=True)
class Staged:
    """Where one item goes in the chunk folder: ``folder/stem.<extension>``."""

    folder: str
    stem: str


def staged_names(items: Sequence[PhotoItem]) -> dict[str, Staged]:
    """The folder and stem of each item, by uuid: ``YYYY/YYYY-MM-DD`` and the original name.

    A second item with the same stem the same day, ignoring case, gets " (2)", then " (3)".
    """
    taken: set[tuple[str, str]] = set()
    result: dict[str, Staged] = {}
    for item in items:
        day = item.taken.date()
        folder = f"{day.year:04d}/{day.isoformat()}"
        name = PurePosixPath(item.filename.replace("/", "_").replace("\\", "_")).name
        base = PurePosixPath(name).stem or "photo"
        stem = base
        number = 1
        while (folder, stem.casefold()) in taken:
            number += 1
            stem = f"{base} ({number})"
        taken.add((folder, stem.casefold()))
        result[item.uuid] = Staged(folder=folder, stem=stem)
    return result


def check_staging(staging: Path) -> None:
    """Refuse a staging folder inside a Photos library package."""
    parts = Path(os.path.abspath(staging)).parts
    if any(part.casefold().endswith(_LIBRARY_SUFFIXES) for part in parts):
        raise PhotosError(
            f"{staging} is inside a Photos library. Choose a staging folder outside it."
        )


def check_space(free: int, chunk_bytes: int) -> None:
    """Raise PhotosError when ``free`` bytes cannot hold the chunk plus ``FREE_MARGIN``."""
    needed = chunk_bytes + FREE_MARGIN
    if free < needed:
        raise PhotosError(
            f"The staging disk has {_gb(free)} free and this chunk needs {_gb(needed)} "
            "(the chunk plus 1 GB). Free some space, choose a smaller --chunk-gb, or another "
            "--staging folder."
        )


def _gb(size: int) -> str:
    return f"{size / GB:.1f} GB"


def new_chunk_folder(staging: Path, now: datetime) -> Path:
    """Make a new, empty chunk folder in ``staging``: never an existing one."""
    staging.mkdir(parents=True, exist_ok=True)
    base = f"chunk-{now.strftime('%Y%m%d-%H%M%S')}"
    for number in range(1, 1000):
        folder = staging / (base if number == 1 else f"{base}-{number}")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder
    raise PhotosError(f"Could not make a new chunk folder in {staging}.")


_CHUNK_FOLDER = re.compile(r"(^|[/\\])chunk-\d{8}-\d{6}(-\d+)?[/\\]?$")


def is_chunk_folder(source: str) -> bool:
    """Whether an archive run of the folder ``source`` was the Photos import's."""
    return _CHUNK_FOLDER.search(source) is not None


def imported(cat: Catalog, bucket: str, objects: Iterable[ArchivedObject]) -> set[int]:
    """The ids of the ``objects`` of ``bucket`` that the Photos import archived: from a chunk
    folder, or to the import's own collection. Also a file that was archived before, when the
    import recorded its photo as another path of it."""
    chunks = {
        str(batch)
        for batch, source in cat.query("SELECT id, source FROM batches WHERE bucket = ?", (bucket,))
        if is_chunk_folder(str(source))
    }
    found = {
        int(object_id)
        for object_id, collection, batch in cat.query(
            "SELECT a.object_id, a.collection, a.batch_id FROM aliases a "
            "JOIN objects o ON o.id = a.object_id WHERE o.bucket = ?",
            (bucket,),
        )
        if batch in chunks or collection == DEFAULT_COLLECTION
    }
    return {
        obj.id
        for obj in objects
        if obj.id in found or obj.batch_id in chunks or obj.collection == DEFAULT_COLLECTION
    }


@dataclass
class Exported:
    """One item after the export: its files (paths in the chunk folder) or the problem."""

    item: PhotoItem
    files: list[str] = field(default_factory=list)
    problem: str | None = None


def export_chunk(
    library: PhotosLibrary,
    items: Sequence[PhotoItem],
    chunk: Path,
    *,
    edited: bool,
    progress: Callable[[int, Exported], None] | None = None,
) -> list[Exported]:
    """Export each item into ``chunk``. Never raises for one item: its problem is recorded.

    A Live Photo whose video was not written, a RAW+JPEG pair whose RAW file was not, or with
    ``edited`` an edited item whose edited version was not, is recorded with a problem, so it
    is never put in the album with only part of it archived.
    """
    names = staged_names(items)
    root = Path(os.path.abspath(chunk))
    results = []
    for number, item in enumerate(items, start=1):
        staged = names[item.uuid]
        folder = root / staged.folder
        exported = Exported(item)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            written = library.export(item, folder, staged.stem, edited=edited)
        except (ExportError, OSError) as error:
            exported.problem = str(error) or type(error).__name__
        else:
            for path in written:
                absolute = Path(os.path.abspath(path))
                if absolute.parent != folder:
                    exported.problem = f"a file was written outside its folder: {path}"
                    break
                exported.files.append(f"{staged.folder}/{absolute.name}")
            if exported.problem is None:
                exported.problem = _missing_part(item, staged.stem, exported.files, edited)
        results.append(exported)
        if progress is not None:
            progress(number, exported)
    return results


def _missing_part(item: PhotoItem, stem: str, files: list[str], edited: bool) -> str | None:
    own = [
        path
        for path in files
        if PurePosixPath(path).stem == stem and not path.casefold().endswith((".xmp", ".aae"))
    ]
    kinds = {media.kind_of(path) for path in own}
    if not files:
        return "nothing was exported"
    if item.live and media.VIDEO not in kinds:
        return "the video of this Live Photo was not exported"
    if item.live and media.PHOTO not in kinds:
        return "the still of this Live Photo was not exported"
    # The JPEG and the RAW file of a pair: two pictures with the item's name (any RAW
    # format, either one used as the original in Photos).
    if item.has_raw and sum(1 for path in own if media.kind_of(path) != media.VIDEO) < 2:
        return "the RAW file of this RAW+JPEG pair was not exported"
    if edited and item.edited:
        name = stem + EDITED_SUFFIX
        if not any(PurePosixPath(path).stem == name for path in files):
            return "the edited version was not exported"
    return None


@dataclass
class AlbumDecision:
    add: list[Exported] = field(default_factory=list)
    left_out: list[tuple[Exported, str]] = field(default_factory=list)


def album_decision(exported: Iterable[Exported], safe: set[str]) -> AlbumDecision:
    """Which items go to the album: those whose every exported file is in ``safe``.

    A burst with hidden frames never goes, even when it was exported (``split_bursts``).

    ``safe`` holds the paths, in the chunk folder, that the safe-to-delete report lists.
    """
    decision = AlbumDecision()
    for one in exported:
        if one.problem is not None:
            decision.left_out.append((one, one.problem))
            continue
        if one.item.burst:  # its hidden frames were not exported (see split_bursts)
            decision.left_out.append((one, BURST_LEFT_OUT))
            continue
        missing = [path for path in one.files if path not in safe]
        if missing:
            names = ", ".join(PurePosixPath(path).name for path in missing)
            decision.left_out.append((one, f"not verified in the archive: {names}"))
            continue
        decision.add.append(one)
    return decision


def failed_items(exported: Sequence[Exported], decision: AlbumDecision) -> list[str]:
    """The uuids of the items to try last next time.

    When no file of a chunk was verified, the upload was declined or stopped: only the items
    that could not be exported count then, unless the chunk is a single item."""
    whole = bool(decision.add) or len(exported) == 1
    return [one.item.uuid for one, _reason in decision.left_out if whole or one.problem is not None]


@dataclass
class Cleanup:
    """What the staging cleanup removed and what it kept, as paths in the chunk folder."""

    removed: list[str] = field(default_factory=list)
    kept: list[tuple[str, str]] = field(default_factory=list)
    folder_removed: bool = False


def _inside_photos_library(path: Path) -> bool:
    return any(part.casefold().endswith(".photoslibrary") for part in path.parts)


def _staged_file(chunk: Path, rel: str) -> tuple[Path | None, str]:
    """The file ``rel`` of ``chunk`` if the cleanup may remove it, else None and why."""
    posix = PurePosixPath(rel)
    if posix.is_absolute() or ".." in posix.parts or not posix.parts:
        return None, "not a path inside the staging folder"
    path = chunk.joinpath(*posix.parts)
    if path.is_symlink():
        return None, "a link, not a copy that IceDepot exported"
    if not path.is_file():
        return None, "not found"
    if not path.resolve().is_relative_to(chunk):
        return None, "not inside the staging folder"
    return path, ""


def remove_staged_copies(chunk: Path, decision: AlbumDecision) -> Cleanup:
    """Remove the copies that this run exported into ``chunk`` and the archive verified.

    Only the files of the items in ``decision.add`` are removed: every one of their files is
    verified and unchanged in the archive (both halves of a Live Photo). Files of items left
    out, and anything else in the folder, are kept. Nothing outside ``chunk`` is touched, and
    nothing in the Photos library: the originals stay in Photos. Empty folders left in
    ``chunk``, and ``chunk`` itself once empty, are removed.
    """
    chunk = chunk.resolve()
    if _inside_photos_library(chunk):
        raise PhotosError(f"{chunk} is inside a Photos library, so IceDepot removes nothing there.")
    cleanup = Cleanup()
    for one in decision.add:
        for rel in one.files:
            path, reason = _staged_file(chunk, rel)
            if path is None:
                cleanup.kept.append((rel, reason))
                continue
            try:
                path.unlink()
            except OSError as error:
                cleanup.kept.append((rel, f"could not be removed: {error.strerror or error}"))
                continue
            cleanup.removed.append(rel)
    for one, _reason in decision.left_out:
        cleanup.kept.extend((rel, "not verified in the archive") for rel in one.files)
    folders = [
        path
        for path in chunk.rglob("*")
        if path.is_dir() and not path.is_symlink() and path.resolve().is_relative_to(chunk)
    ]
    for folder in [*sorted(folders, key=lambda p: len(p.parts), reverse=True), chunk]:
        if any(folder.iterdir()):
            continue
        try:
            folder.rmdir()
        except OSError:
            continue
        if folder == chunk:
            cleanup.folder_removed = True
    return cleanup
