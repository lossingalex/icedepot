# SPDX-License-Identifier: Apache-2.0
"""What every page shows around its content: navigation, badges, the run under way and a line
on the archive's health (specs/web-design).

No page waits for AWS here: the health line repeats the last check a page made
(``LastOverview``), the lock sign what was last read (``LockWatch``, which reads again in the
background), and the badges read the local restore records only.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Any

from starlette.requests import Request

from icedepot.core import archive_job, auth, catalog, health, restore, status, sync
from icedepot.web import guide, human
from icedepot.web.lock import LockWatch
from icedepot.web.review_list import progress
from icedepot.web.runner import Review

log = logging.getLogger(__name__)

OverviewProvider = Callable[[], status.Overview]


@dataclass(frozen=True)
class Place:
    """One entry of the navigation. ``paths`` are the addresses that belong to it."""

    key: str
    label: str
    href: str
    icon: str
    paths: tuple[str, ...]
    only_wide: bool = False  # on a phone it is in the top bar, not in the bottom tabs


# A folder or ticked files; the delete page of one file belongs to the library, as the file does.
DELETE_PLACES = ("/delete/folder", "/delete/files", "/delete/run")
PLACES = (
    Place("overview", "Overview", "/", "house", (), only_wide=True),
    Place("library", "Library", "/library", "images", ("/library",)),
    Place("folders", "Folders", "/browse", "folder", ("/browse", "/move", *DELETE_PLACES)),
    Place("archive", "Archive", "/archive", "upload", ("/archive",)),
    Place("restore", "Restore", "/restore", "download", ("/restore",)),
    Place(
        "health",
        "Health",
        "/health",
        "shield-check",
        ("/health", "/setup", "/unlock", "/sign-in", "/sign-out"),
        only_wide=True,
    ),
    Place("settings", "Settings", "/settings", "settings", ("/settings",), only_wide=True),
)
FROM_THE_LIBRARY = ("/file", "/share", "/delete")


def place_of(path: str) -> str:
    """The navigation entry a page belongs to. One file, share and delete belong to the library."""
    if path == "/":
        return "overview"
    for place in PLACES:
        if any(path == one or path.startswith(f"{one}/") for one in place.paths):
            return place.key
    return "library" if path.startswith(FROM_THE_LIBRARY) else ""


class LastOverview:
    """Calls the real overview, and keeps its last answer for the pages that must not wait."""

    def __init__(self, provider: OverviewProvider, locks: LockWatch | None = None) -> None:
        self._provider = provider
        self._locks = locks
        self._guard = threading.Lock()
        self._last: status.Overview | None = None

    def __call__(self) -> status.Overview:
        found = self._provider()
        self.keep(found)
        return found

    def keep(self, found: status.Overview) -> None:
        """Not an answer from before a sign-out: it would show that person again."""
        if found.connection.ended:
            return
        with self._guard:
            self._last = found
        if self._locks is not None:
            self._locks.keep(found)

    @property
    def last(self) -> status.Overview | None:
        with self._guard:
            return self._last


@dataclass(frozen=True)
class HealthLine:
    """The archive's health in a few words. ``kind`` is ok, warning, problem or unknown."""

    kind: str
    title: str
    detail: str = ""


_SIGN_IN_LINES = {
    auth.SignIn.NOT_SIGNED_IN: HealthLine("warning", "Not signed in", "Sign in to archive"),
    auth.SignIn.ROOT: HealthLine("problem", "Root user", "Sign in as your IceDepot user"),
    auth.SignIn.SETUP_MISSING: HealthLine("warning", "Setup not done", "See the setup steps"),
    auth.SignIn.OFFLINE: HealthLine("warning", "AWS not reached", "Check your connection"),
}


def health_line(last: status.Overview | None) -> HealthLine:
    if last is None:
        return HealthLine("unknown", "Not checked yet", "Open the overview to check")
    connection = last.connection
    if connection.state is not auth.SignIn.READY:
        return _SIGN_IN_LINES.get(connection.state, HealthLine("unknown", "Not signed in"))
    who = f"Signed in as {connection.identity.name}" if connection.identity else "Signed in"
    count = sum(1 for result in last.results if result.status is health.Status.PROBLEM)
    if count:
        noun = "problem" if count == 1 else "problems"
        return HealthLine("problem", f"{count} {noun} in the bucket", who)
    if any(result.status is health.Status.WARNING for result in last.results):
        return HealthLine("warning", "Archive needs a look", who)
    return HealthLine("ok", "Archive healthy", who)


@dataclass(frozen=True)
class RunPill:
    """The archive run or the delete under way, for the sidebar of every page."""

    title: str
    detail: str
    percent: int | None = None
    id: int = 0
    href: str = ""  # its page, when it is not an archive run


def run_pill(review: Review | None) -> RunPill | None:
    state = review.job.view() if review is not None else None
    if review is None or state is None or not state.running:
        return None
    phase = archive_job.Phase
    if state.phase is phase.UPLOADING:
        return RunPill(
            "Upload paused" if state.paused else "Uploading",
            f"{state.done:,} of {state.to_do:,} files",
            progress(state),
            review.id,
        )
    if state.checking_again:
        return RunPill("Checking for changes", state.folder.name, id=review.id)
    if state.phase is phase.HASHING:
        detail = f"{state.hashed:,} of {state.to_hash:,} files"
        return RunPill("Reading files", detail, progress(state), review.id)
    title = "Finishing" if state.phase is phase.FINISHING else "Reading the folder"
    return RunPill(title, state.folder.name, id=review.id)


@dataclass(frozen=True)
class RestoreCounts:
    """Files in the open basket, and files whose restored copy waits to be downloaded."""

    basket: int = 0
    ready: int = 0


def restore_counts(open_catalog: Callable[[], catalog.Catalog]) -> RestoreCounts:
    """Read from the local restore records; zero when there are none or they cannot be read."""
    if not restore.store_path().exists():
        return RestoreCounts()
    try:
        with open_catalog() as cat:
            bucket = cat.last_bucket()
        if bucket is None:
            return RestoreCounts()
        now = datetime.now(UTC)
        ready: set[str] = set()
        with restore.open_store() as store:
            open_id = store.open_id(bucket)
            basket = store.basket(open_id) if open_id else None
            for requested in store.requested(bucket):
                fetched = store.downloads(requested.id)
                ready.update(item.key for item in requested.items if _waits(item, fetched, now))
        return RestoreCounts(basket.files if basket else 0, len(ready))
    except (catalog.CatalogError, restore.RestoreError) as error:
        log.warning("Navigation: the restore records cannot be read: %s", error)
        return RestoreCounts()


def _waits(item: restore.Item, fetched: dict[str, restore.Download], now: datetime) -> bool:
    """Whether the restored copy of ``item`` can still be downloaded and was not yet."""
    if item.state != restore.READY:
        return False
    expires = human.parse(item.expires_at)
    if expires is not None and expires <= now:
        return False
    record = fetched.get(item.key)
    return record is None or record.state != restore.VERIFIED


@dataclass(frozen=True)
class Shell:
    """The parts of one app the shell reads. Kept in ``app.state.shell``."""

    overview: LastOverview
    review: Callable[[], Review | None]
    open_catalog: Callable[[], catalog.Catalog]
    locks: LockWatch
    deleting: Callable[[], RunPill | None] = lambda: None
    wifi_on: Callable[[], bool] = lambda: False

    def synced(self) -> str:
        """When the catalog last matched the bucket, such as ``5 min ago``."""
        last = self.overview.last
        bucket = last.connection.bucket if last is not None else None
        record = sync.load_records().get(bucket) if bucket else None
        return human.ago(record.synced_at) if record is not None else ""


def context(request: Request) -> dict[str, Any]:
    """Jinja context processor: ``shell`` for the base template."""
    found: Shell | None = getattr(request.app.state, "shell", None)
    values: dict[str, Any] = {
        "places": PLACES,
        "active": place_of(request.url.path),
        "version": version("icedepot"),
        "help": guide.topic_of(request.url.path),
        "guide": f"{guide.GUIDE_URL}/README.md",
    }
    if found is not None:
        values.update(
            health=health_line(last := found.overview.last),
            signed_in=last is not None and last.connection.somebody,
            run=found.deleting() or run_pill(found.review()),
            restore=restore_counts(found.open_catalog),
            synced=found.synced(),
            wifi=found.wifi_on(),
            lock=found.locks.sign,  # called only by the frame, so only pages look again
        )
    return {"shell": values}
