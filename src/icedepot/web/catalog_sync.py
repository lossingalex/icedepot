# SPDX-License-Identifier: Apache-2.0
"""The catalog sync of the overview and the health page (specs/catalog-sync): once per server
run, then on demand.

The sync runs as the server's one run (see ``ArchiveRunner.run_other``), so it never overlaps
a plan or an upload of the archive page.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from icedepot.core import auth, sync
from icedepot.web import human
from icedepot.web.runner import ArchiveRunner

# Syncs the catalog of a bucket, given the connection that reaches it.
SyncFunction = Callable[[auth.Connection, str], sync.SyncResult]


@dataclass(frozen=True)
class SyncView:
    """What the pages show about the catalog sync."""

    running: bool = False
    line: str = ""
    problem: bool = False
    warnings: list[str] = field(default_factory=list)


class CatalogSyncer:
    def __init__(self, runner: ArchiveRunner, run: SyncFunction | None = None) -> None:
        self._runner = runner
        self._run = run or (lambda connection, bucket: sync.sync(connection.client("s3"), bucket))
        self._guard = threading.Lock()
        self._started = False
        self._running = False
        self._again = False
        self._last: SyncView | sync.SyncResult = SyncView()

    def start_once(self, connection: auth.Connection) -> None:
        """Start the first sync of this server run, when none was started yet."""
        with self._guard:
            if self._started:
                return
        self.start(connection)

    def start(self, connection: auth.Connection) -> bool:
        """Start a sync. False when signed out, or a sync, plan or upload is under way."""
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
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
        with self._guard:
            self._started = True
        return True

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
            last = self._sync(connection, bucket)
            with self._guard:
                if self._again:
                    self._again = False
                    continue
                self._last = last
                self._running = False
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
