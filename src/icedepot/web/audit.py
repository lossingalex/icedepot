# SPDX-License-Identifier: Apache-2.0
"""The integrity audit of the health page (specs/integrity-audit).

The audit runs as the server's one run (see ``ArchiveRunner.run_other``), so it never overlaps
an archive run or a catalog sync. The page keeps the last result of this server run.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from icedepot.core import audit, auth, catalog
from icedepot.web.archive import ArchiveRunner

log = logging.getLogger(__name__)

# Fixed texts: an error's own text can hold a role's ARN or a path, so it goes to the log only.
_DETAILS = "The details are in the terminal window where IceDepot runs."
AUDIT_FAILED = (
    "The audit could not run: the bucket could not be read. Check that you are signed in, then "
    f"try again. {_DETAILS}"
)
CATALOG_FAILED = f"The audit could not run: the catalog cannot be read right now. {_DETAILS}"
UNEXPECTED = f"The audit could not run: unexpected error. {_DETAILS}"

# Audits a bucket, given the connection that reaches it and whether to check each object.
AuditFunction = Callable[[auth.Connection, str, bool], audit.AuditResult]


def _audit_with_local_catalog(
    connection: auth.Connection, bucket: str, check_objects: bool
) -> audit.AuditResult:
    with catalog.open_read_only() as local:
        return audit.audit(connection.client("s3"), bucket, local, check_objects=check_objects)


@dataclass(frozen=True)
class AuditView:
    """What the pages show about the audit. ``at`` is when the last one ended."""

    running: bool = False
    result: audit.AuditResult | None = None
    error: str = ""
    at: datetime | None = None


class Auditor:
    def __init__(self, runner: ArchiveRunner, run: AuditFunction | None = None) -> None:
        self._runner = runner
        self._run = run or _audit_with_local_catalog
        self._guard = threading.Lock()
        self._running = False
        self._view = AuditView()

    def start(self, connection: auth.Connection, check_objects: bool) -> bool:
        """Start an audit. False when signed out, or an audit, an archive run or a sync is
        under way."""
        if connection.state is not auth.SignIn.READY or connection.bucket is None:
            return False
        bucket = connection.bucket
        with self._guard:
            if self._running:
                return False
            self._running = True
        if not self._runner.run_other(lambda: self._work(connection, bucket, check_objects)):
            with self._guard:
                self._running = False
            return False
        return True

    def _work(self, connection: auth.Connection, bucket: str, check_objects: bool) -> None:
        try:
            view = AuditView(result=self._run(connection, bucket, check_objects))
        except audit.AuditError as error:
            log.warning("Audit: %s", error)
            view = AuditView(error=AUDIT_FAILED)
        except catalog.CatalogError as error:
            log.warning("Audit: catalog not read: %s", error)
            view = AuditView(error=CATALOG_FAILED)
        except Exception:  # never leave the audit looking alive
            log.exception("Audit: unexpected error")
            view = AuditView(error=UNEXPECTED)
        with self._guard:
            self._view = replace(view, at=datetime.now(UTC))
            self._running = False

    def view(self) -> AuditView:
        with self._guard:
            if self._running:
                return AuditView(running=True)
            return self._view
