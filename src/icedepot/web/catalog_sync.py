# SPDX-License-Identifier: Apache-2.0
"""The catalog sync of the pages (specs/catalog-sync): when a page finds the last one old, on
demand, and before a page says what is safe to delete.

The sync runs as the server's one run (see ``ArchiveRunner.run_other``), so it never overlaps
a plan or an upload of the archive page.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field

from icedepot.core import auth, sync
from icedepot.web import human
from icedepot.web.runner import ArchiveRunner

# Syncs the catalog of a bucket, given the connection that reaches it.
SyncFunction = Callable[[auth.Connection, str], sync.SyncResult]

SYNC_AGAIN_SECONDS = 10 * 60  # another computer may have deleted files since
REFRESH_WAIT_SECONDS = 5.0  # what a page waits for a sync at most


@dataclass(frozen=True)
class SyncView:
    """What the pages show about the catalog sync."""

    running: bool = False
    line: str = ""
    problem: bool = False
    warnings: list[str] = field(default_factory=list)


class CatalogSyncer:
    def __init__(
        self,
        runner: ArchiveRunner,
        run: SyncFunction | None = None,
        clock: Callable[[], float] = time.time,
        look: Callable[[auth.Connection, str], bool] | None = None,
    ) -> None:
        self._runner = runner
        self._look = look or (lambda connection, bucket: sync.look(connection.client("s3"), bucket))
        self._run = run or (lambda connection, bucket: sync.sync(connection.client("s3"), bucket))
        self._clock = clock
        self._guard = threading.Lock()
        self._ended = threading.Condition(self._guard)
        self._synced_at: float | None = None  # when a sync last began or ended, by the clock
        self._begun = 0  # syncs begun, and which of them ended last
        self._done = 0
        self._running = False
        self._again = False
        self._last: SyncView | sync.SyncResult = SyncView()

    def start_when_old(self, connection: auth.Connection) -> None:
        """Start a sync when there was none in this server run, or the last one is old."""
        with self._guard:
            if self._synced_at is not None:
                age = self._clock() - self._synced_at
                if 0 <= age < SYNC_AGAIN_SECONDS:  # below 0: the clock was set back
                    return
        self.start(connection)

    def start(self, connection: auth.Connection) -> bool:
        """Start a sync. False when signed out, or a sync, plan or upload is under way."""
        if (
            connection.state is not auth.SignIn.READY
            or connection.bucket is None
            or connection.ended
        ):
            return False
        bucket = connection.bucket
        with self._guard:
            if self._running:
                return False
            self._running = True
        if not self._runner.run_other(lambda: self._work(connection, bucket)):
            with self._guard:
                self._running = False
            return False
        return True

    def refresh(self, connection: auth.Connection, seconds: float = REFRESH_WAIT_SECONDS) -> bool:
        """Whether this computer knows of every delete in the bucket. Looks first, which is quick
        and also works during an upload here. When something changed, syncs and waits for it,
        ``seconds`` at most in all: True when a sync that began after this call succeeded, False
        when it did not, when it takes longer (it goes on), and when other work is under way."""
        until = time.monotonic() + seconds
        same = self._nothing_new(connection, seconds)
        if same is not False:
            return same is True
        with self._guard:
            wanted = self._begun + 1
        for wait in (0.05, 0.2, None):  # a sync that ended just now may not have made room yet
            if self.start(connection) or self._join():
                break
            if wait is None:
                return False
            time.sleep(wait)
        with self._ended:
            if not self._ended.wait_for(lambda: self._done >= wanted, until - time.monotonic()):
                return False
            last = self._last
        return (
            isinstance(last, sync.SyncResult)
            and last.bucket == connection.bucket
            and last.action is not sync.Action.BUSY
        )

    def _nothing_new(self, connection: auth.Connection, seconds: float) -> bool | None:
        """None when AWS does not answer in time."""
        bucket = connection.bucket
        if connection.state is not auth.SignIn.READY or bucket is None or connection.ended:
            return None
        found: list[bool] = []

        def work() -> None:
            with suppress(Exception):
                found.append(self._look(connection, bucket))

        thread = threading.Thread(target=work, name="icedepot-look", daemon=True)
        thread.start()
        thread.join(seconds)
        return found[0] if found else None

    def _join(self) -> bool:
        """Ask the sync under way to look at the bucket once more. False when there is none."""
        with self._guard:
            self._again = self._running
            return self._running

    def after_change(self, connection: auth.Connection) -> None:
        """Send this computer's catalog to the bucket soon: files were moved. A sync under way
        is done once more, and an upload under way sends the catalog when it ends."""
        with self._guard:
            if self._running:
                self._again = True
                return
        self.start(connection)

    def _work(self, connection: auth.Connection, bucket: str) -> None:
        while True:
            with self._guard:
                self._begun += 1
                self._synced_at = self._clock()
            last = self._sync(connection, bucket)
            with self._ended:
                self._synced_at = self._clock()
                if self._again:
                    self._again = False
                    continue
                self._last = last
                self._done = self._begun
                self._running = False
                self._ended.notify_all()
                return

    def _sync(self, connection: auth.Connection, bucket: str) -> SyncView | sync.SyncResult:
        try:
            return self._run(connection, bucket)
        except sync.SyncError as error:
            return SyncView(line=f"The catalog was not synced: {error}.", problem=True)
        except Exception as error:  # never leave the sync looking alive
            return SyncView(
                line=f"The catalog was not synced: unexpected error ({type(error).__name__}).",
                problem=True,
            )

    def view(self) -> SyncView:
        with self._guard:
            if self._running:
                return SyncView(running=True, line="Syncing the catalog with the bucket…")
            last = self._last
        if isinstance(last, SyncView):
            return last
        # In words at each look, not once: "today" is "yesterday" a day later.
        return SyncView(
            line=last.summary(human.when),
            problem=last.action is sync.Action.BUSY,
            warnings=list(last.warnings),
        )
