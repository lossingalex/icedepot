# SPDX-License-Identifier: Apache-2.0
"""Delete a folder, or files from one folder, from the archive (specs/archive-delete).

A file has one place where IceDepot shows it (``core.places``) and maybe others: the paths
where the same content was found again. Deleting a folder takes away the places in it. A file
with no place left leaves the archive, through ``core.archive_delete`` with all its checks. A
file with another place stays in the archive, and is shown there.

Two records keep that through a sync, a merge and a rebuild, also on an older IceDepot: a move
record (``core.moves``) for a file that is shown elsewhere now, and a deletion record that names
the paths taken out (``core.deletions``). The path a file was archived from stays recorded, as
after any move, but is no place once the file is shown elsewhere.

What another computer recorded can decide whether a file has a place left. So the plan is made
again under the archive lock, on a catalog that is the bucket's newest one, and nothing is
deleted unless it is the plan the person saw. No local file is read, changed or deleted.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import archive_delete, catalog, deletions, marker, moves, places, snapshot, sync
from icedepot.core.archive_delete import (
    CHANGED,
    Changed,
    DeleteError,
    NotConfirmed,
    NotFound,
)
from icedepot.core.catalog import STATUS_UPLOADING, STATUS_VERIFIED, ArchivedObject, Catalog
from icedepot.core.moves import Place
from icedepot.core.plan import is_key_of


@dataclass(frozen=True)
class Staying:
    """A file that loses places in the folder and stays in the archive."""

    key: str
    sha256: str
    size: int
    shown: Place  # where it is shown now
    then: Place  # where it is shown afterwards
    paths: tuple[Place, ...] = ()  # its other paths that are taken out of the records

    @property
    def moves(self) -> bool:
        return self.then != self.shown


@dataclass(frozen=True)
class PlacePlan:
    """What deleting some folders, or files at the place they are shown, does."""

    bucket: str
    folders: tuple[Place, ...]
    keys: tuple[str, ...]
    leaving: archive_delete.DeletePlan
    staying: tuple[Staying, ...] = ()
    uploading: int = 0  # files that stay because their upload is not finished
    not_shown: int = 0  # files that stay as they are: their other path is too long to be shown
    empty: tuple[Place, ...] = ()  # those of ``folders`` that the person made and hold no file

    @property
    def count(self) -> int:
        return len(self.leaving.items) + len(self.staying)

    @property
    def fingerprint(self) -> str:
        """Tells whether another plan does exactly the same."""
        kept = [
            [one.key, one.sha256, one.size, one.shown, one.then, one.paths] for one in self.staying
        ]
        found = [archive_delete.fingerprint(self.leaving), kept, self.uploading, self.not_shown]
        return hashlib.sha256(json.dumps(found).encode()).hexdigest()


def _inside(folders: Iterable[Place]) -> Callable[[Place], bool]:
    """Whether a place is in one of ``folders``, at any depth."""
    wanted = {places.join(*folder) for folder in folders}

    def inside(place: Place) -> bool:
        above = places.join(*place).rpartition("/")[0]
        while above and above not in wanted:
            above = above.rpartition("/")[0]
        return bool(above)

    return inside


def _objects_in(cat: Catalog, bucket: str, folder: Place) -> dict[int, None]:
    """The ids of the files with a place in ``folder``: shown there, or recorded there too."""
    collection, path = folder
    return {
        int(row[0]): None
        for row in cat.query(
            "SELECT id FROM (SELECT id, place_path AS path FROM objects WHERE bucket = ? "
            "AND place_collection = ? AND place_path >= ? AND place_path < ? "
            "UNION SELECT o.id, o.place_path FROM aliases a JOIN objects o ON o.id = a.object_id "
            "WHERE o.bucket = ? AND a.collection = ? AND a.rel_path >= ? AND a.rel_path < ?) "
            "ORDER BY path, id",
            (bucket, collection, *places.below(path)) * 2,
        )
    }


def _other_paths(cat: Catalog, bucket: str) -> dict[int, list[Place]]:
    """The other paths recorded for each file that has some."""
    found: dict[int, list[Place]] = {}
    for object_id, collection, path in cat.query(
        "SELECT a.object_id, a.collection, a.rel_path FROM aliases a "
        "JOIN objects o ON o.id = a.object_id WHERE o.bucket = ? "
        "ORDER BY a.collection, a.rel_path",
        (bucket,),
    ):
        found.setdefault(int(object_id), []).append((str(collection), str(path)))
    return found


def _chosen(cat: Catalog, bucket: str, keys: Iterable[str]) -> list[ArchivedObject]:
    found = []
    for key in dict.fromkeys(keys):
        obj = cat.object_by_key(key, bucket)
        if obj is None or obj.status != STATUS_VERIFIED:
            raise NotFound(f"{key} is not an archived file of {bucket} in the catalog.")
        found.append(obj)
    return found


def plan(
    cat: Catalog,
    bucket: str,
    *,
    folders: Iterable[Place] = (),
    keys: Iterable[str] = (),
    now: datetime | None = None,
) -> PlacePlan:
    """What deleting these folders, and the files of ``keys`` where they are shown, does.

    Reads the catalog only. Raises NotFound when there is nothing there to delete.
    """
    folders, keys = tuple(folders), tuple(keys)
    if any(not collection for collection, _ in folders):
        raise NotFound("Choose a folder.")  # never the whole archive at once
    chosen = _chosen(cat, bucket, keys)
    # The video of a Live Photo goes with its photo when both are shown in one folder.
    videos = [
        (video, photo)
        for video, photo in archive_delete.live_videos(cat, chosen)
        if _folder(video.place) == _folder(photo.place)
    ]
    chosen += [video for video, _ in videos]
    live_of = {video.id: places.join(*photo.place) for video, photo in videos}
    ticked = {obj.id for obj in chosen}
    found = {obj.id: obj for obj in chosen}
    empty = []
    for folder in folders:
        held = _objects_in(cat, bucket, folder)
        if not held and moves.made_in(cat, bucket, folder):
            empty.append(folder)
        for object_id in held:
            obj = found.get(object_id) or cat.object_by_id(object_id)
            if obj is not None:
                found[object_id] = obj
    inside = _inside(folders)
    others = _other_paths(cat, bucket)
    leaving: list[ArchivedObject] = []
    staying: list[Staying] = []
    uploading = not_shown = 0
    for obj in found.values():
        shown = obj.place
        gone = inside(shown) or obj.id in ticked
        paths = others.get(obj.id, [])
        # A ticked file goes from its folder: a second copy next to it is not another place.
        taken = tuple(
            path
            for path in paths
            if inside(path) or (obj.id in ticked and _folder(path) == _folder(shown))
        )
        left = [path for path in paths if path not in taken]
        if obj.status == STATUS_UPLOADING:
            uploading += gone
        elif not gone:
            if obj.status == STATUS_VERIFIED:
                staying.append(Staying(obj.key, obj.sha256, obj.size, shown, shown, taken))
        elif not left:
            leaving.append(obj)
        elif obj.status == STATUS_VERIFIED:
            then = next((path for path in left if places.is_place(*path)), None)
            if then is None:
                not_shown += 1
            else:
                staying.append(Staying(obj.key, obj.sha256, obj.size, shown, then, taken))
    if not leaving and not staying:
        raise NotFound(
            "The files there are still being uploaded. Finish the archive run first."
            if uploading
            else "No archived file is there."
        )
    moving = [(one.key, one.then) for one in staying if one.moves]
    free = moves.free_places(cat, bucket, moving, [obj.key for obj in leaving])
    staying = [replace(one, then=free.get(one.key, one.then)) for one in staying]
    kept_videos = archive_delete.videos_kept(cat, ticked)
    return PlacePlan(
        bucket,
        folders,
        keys,
        archive_delete.plan_objects(
            cat, bucket, leaving, live_of=live_of, kept_videos=kept_videos, now=now
        ),
        tuple(staying),
        uploading,
        not_shown,
        tuple(empty),
    )


def _folder(place: Place) -> Place:
    return place[0], place[1].rpartition("/")[0]


@dataclass(frozen=True)
class Line:
    """One file of a plan, for the terminal and the page."""

    path: str  # the place that goes
    key: str = ""  # its key, when it is not the one of that place: it was moved there
    stays_at: str = ""
    notes: tuple[str, ...] = ()


def leaving_lines(wanted: PlacePlan) -> list[Line]:
    """The files that leave the archive. Those archived under another name come first: a file
    that somebody moved into the folder must not go unseen."""
    lines = []
    for item in wanted.leaving.items:
        path = item.place
        notes = [f"the video of the Live Photo {item.live_of}"] if item.live_of else []
        notes += [f"also recorded as {other}" for other in item.other_places]
        if item.video_kept:
            notes.append(f"its short video, {item.video_kept}, stays in the archive")
        if not item.in_bucket:
            notes.append("not in the bucket any more, only its records go")
        collection, _, rest = path.partition("/")
        same = is_key_of(item.key, collection, rest)
        lines.append(Line(path, "" if same else item.key, notes=tuple(notes)))
    return sorted(lines, key=lambda line: not line.key)


def staying_lines(wanted: PlacePlan) -> list[Line]:
    """The files that stay in the archive, with the place where each one is shown."""
    return [
        Line(places.join(*path), stays_at=places.join(*one.then))
        for one in wanted.staying
        for path in ([one.shown] if one.moves else one.paths)
    ]


@dataclass
class Outcome:
    """What was done. ``result`` is None when no file had to leave the archive."""

    result: archive_delete.DeleteResult | None = None
    stayed: int = 0  # files taken out of the folder that stay in the archive
    not_moved: str = ""  # why the files that stay are still shown in the folder
    saved: snapshot.Saved | None = None
    merged: sync.SyncResult | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def deleted(self) -> int:
        return len(self.result.deleted) if self.result else 0

    @property
    def moved(self) -> int:
        """Files that were moved elsewhere while the delete ran: they stay in the archive."""
        return len(self.result.moved) if self.result else 0

    @property
    def stopped(self) -> bool:
        return self.result is not None and self.result.stopped

    @property
    def complete(self) -> bool:
        failed = self.result is not None and (self.result.failed or self.result.stopped)
        return not failed and not self.not_moved


def run(
    wanted: PlacePlan,
    *,
    s3: Any,
    admin_s3: Any = None,
    open_catalog: Callable[[], Catalog] = catalog.open_catalog,
    confirmed: bool,
    device: str | None = None,
    clock: archive_delete.Clock = lambda: datetime.now(UTC),
    progress: archive_delete.Progress | None = None,
    stopped: Callable[[], bool] = lambda: False,
) -> Outcome:
    """Take the archive lock, do what the plan says, save a catalog snapshot, give the lock back.

    ``admin_s3`` may be None only when no file leaves the archive. The files that leave go
    first, then the places of those that stay: a run that stops half way leaves the rest in the
    folder, and deleting the folder again goes on. Raises, with nothing changed, NotConfirmed,
    MarkerError (the lock cannot be taken), Changed (the archive is not the one of the plan),
    NotCertain (the bucket does not say what other computers recorded) and
    DeleteError (a check failed, or the record could not be written).
    """
    if not confirmed:
        raise NotConfirmed("The delete was not confirmed, so nothing was deleted.")
    if wanted.leaving.items and admin_s3 is None:
        raise DeleteError("The IceDepotAdmin role is needed. Nothing was deleted.")
    held = marker.acquire(s3, wanted.bucket)
    outcome = Outcome()
    try:
        with held.keep_alive():
            with open_catalog() as cat:
                _check_same(wanted, s3, held, cat)
                if wanted.leaving.items:
                    outcome.result = archive_delete.delete(
                        wanted.leaving,
                        s3=s3,
                        admin_s3=admin_s3,
                        cat=cat,
                        confirmed=True,
                        device=device,
                        clock=clock,
                        progress=progress,
                        stopped=lambda: stopped() or held.lost,
                    )
                if wanted.staying and outcome.complete:
                    _take_out(wanted, s3, cat, open_catalog, outcome, device, clock)
                if outcome.complete:
                    _forget_folders(wanted, s3, open_catalog, outcome, device, clock)
            if outcome.stayed or (outcome.result is not None and outcome.result.changed):
                _save(s3, wanted.bucket, held, outcome)
    except BaseException:
        archive_delete.release_lock(held, None, wanted.bucket)
        raise
    warning = archive_delete.release_lock(held, outcome.saved, wanted.bucket)
    if warning:
        outcome.warnings.append(warning)
    return outcome


def _check_same(wanted: PlacePlan, s3: Any, held: marker.Held, cat: Catalog) -> None:
    """Raise Changed unless the plan is still the same on the bucket's newest catalog."""
    archive_delete.settle(s3, wanted.bucket, held, cat)
    try:
        again = plan(cat, wanted.bucket, folders=wanted.folders, keys=wanted.keys)
    except NotFound:
        raise Changed(CHANGED) from None
    if again.fingerprint != wanted.fingerprint:
        raise Changed(CHANGED)


def _take_out(
    wanted: PlacePlan,
    s3: Any,
    cat: Catalog,
    open_catalog: Callable[[], Catalog],
    outcome: Outcome,
    device: str | None,
    clock: archive_delete.Clock,
) -> None:
    """Take the files that stay out of the folder: show them at their other place, then take
    their paths in the folder out of the records."""
    device = device or marker.device_name()
    moving = tuple(
        moves.Moved(one.key, one.size, one.shown, one.then) for one in wanted.staying if one.moves
    )
    paths = [(one.key, *path) for one in wanted.staying for path in one.paths]
    try:
        if moving:
            moves.run(
                moves.MovePlan(wanted.bucket, moving),
                s3=s3,
                open_catalog=open_catalog,
                device=device,
                clock=clock,
            )
            outcome.stayed = len(moving)
        if paths:
            deletions.write(s3, wanted.bucket, clock(), device, paths=paths)
            cat.remove_aliases(wanted.bucket, paths)
    except (ClientError, BotoCoreError) as error:
        outcome.not_moved = f"the record could not be written ({deletions.reason(error)})"
        return
    except (moves.MoveError, catalog.CatalogError) as error:
        outcome.not_moved = str(error)
        return
    outcome.stayed = len(wanted.staying)


def _forget_folders(
    wanted: PlacePlan,
    s3: Any,
    open_catalog: Callable[[], Catalog],
    outcome: Outcome,
    device: str | None,
    clock: archive_delete.Clock,
) -> None:
    """A folder that the user made does not stay as an empty one after its delete."""
    try:
        moves.forget_folders(
            wanted.folders,
            wanted.bucket,
            s3=s3,
            open_catalog=open_catalog,
            device=device,
            clock=clock,
        )
    except (moves.MoveError, catalog.CatalogError) as error:
        names = ", ".join(places.join(*folder) for folder in wanted.folders)
        outcome.warnings.append(f"Folders without files still show ({names}): {error}")


def _save(s3: Any, bucket: str, held: marker.Held, outcome: Outcome) -> None:
    try:
        settled = sync.save_under_lock(s3, bucket, held, deleting=True)
    except sync.SyncError as error:
        outcome.warnings.append(
            f"Catalog snapshot not saved: {sync.snapshot_problem(error)}. "
            "Run `icedepot snapshot` to save one."
        )
        return
    outcome.saved, outcome.merged = settled.saved, settled.merged
