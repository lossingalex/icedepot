# SPDX-License-Identifier: Apache-2.0
"""`icedepot delete KEY...`: delete archived files from the archive (specs/archive-delete).

Shows what will be deleted and the early-deletion charge, then asks the person to type
``delete``. There is no option to skip that question. The deletes go through the
``IceDepotAdmin`` role, which needs a sign-in with MFA in the last 12 hours; that is checked
before the question, so nobody confirms a delete that cannot be done.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

import typer

from icedepot.cli.main import _marker_error, _print_saved, _signed_in
from icedepot.core import archive_delete, auth, catalog, cost, marker, status, sync
from icedepot.core.archive_job import format_size
from icedepot.core.report import printable
from icedepot.web.app import OverviewProvider

AdminClient = Callable[[auth.Connection], Any]

QUESTION = f"Type {archive_delete.CONFIRM_WORD} to delete these files for good"


def _print_plan(deletion: archive_delete.DeletePlan) -> None:
    count = len(deletion.items)
    typer.echo(
        f"Bucket {deletion.bucket}: {count} file{'' if count == 1 else 's'} to delete, "
        f"{format_size(deletion.size)}."
    )
    for line in archive_delete.summary_lines(deletion):
        typer.echo(f"  {printable(line)}")
    typer.echo(deletion.charge_text())
    typer.echo(
        "Every version of these files and of their thumbnails and previews is removed, and "
        "their catalog records. This cannot be undone. Your local files are not touched."
    )


def _confirmed() -> bool:
    try:
        answer = typer.prompt(QUESTION, default="", show_default=False)
    except typer.Abort:
        return False
    return str(answer).strip() == archive_delete.CONFIRM_WORD


def _print_outcome(outcome: archive_delete.Outcome) -> int:
    result = outcome.result
    for key in result.deleted:
        typer.echo(f"Deleted: {printable(key)}")
    typer.echo(
        f"Deleted {len(result.deleted)} file{'' if len(result.deleted) == 1 else 's'} and "
        f"{archive_delete.things(result.thumbs_removed)}. Deletion record: {result.record_key}."
    )
    if outcome.merged is not None:
        for line in sync.merge_lines(outcome.merged):
            typer.echo(printable(line))
    if outcome.saved is not None:
        _print_saved(outcome.saved)
    for leftover in result.leftovers:
        typer.echo(
            f"Left in the bucket (a thumbnail or preview of a deleted file; delete it in the "
            f"S3 console when you like): {printable(leftover)}",
            err=True,
        )
    for warning in outcome.warnings:
        typer.echo(f"Warning: {warning}", err=True)
    if result.failed:
        typer.echo(f"Error: stopped at {printable(result.failed)}.", err=True)
        for key in result.not_done:
            typer.echo(f"Not deleted: {printable(key)}", err=True)
        return 1
    return 0


def _sync_before_plan(s3: Any, bucket: str) -> None:
    """Sync the catalog so the plan shows what other computers recorded. Never raises."""
    try:
        result = sync.sync(s3, bucket)
    except sync.SyncError as error:
        typer.echo(
            f"Warning: the catalog was not synced with the bucket: {printable(str(error))}. "
            f"{sync.staleness_line(bucket)}",
            err=True,
        )
        typer.echo("")
        return
    if result.action not in (sync.Action.UP_TO_DATE, sync.Action.NOTHING):
        typer.echo(printable(result.summary()))
    for line in result.warnings:
        typer.echo(f"Warning: {printable(line)}.", err=True)
    if result.action is sync.Action.BUSY:
        typer.echo(f"Warning: {sync.staleness_line(bucket)}", err=True)
    typer.echo("")


def run_delete(
    keys: list[str],
    overview: OverviewProvider = status.overview,
    admin: AdminClient = auth.admin_client,
) -> int:
    """Delete archived files after the person confirms. Returns the exit code."""
    ready = _signed_in(overview)
    if ready is None:
        return 1
    connection = ready.connection
    bucket = str(connection.bucket)
    _sync_before_plan(connection.client("s3"), bucket)
    try:
        with catalog.open_read_only() as cat:
            deletion = archive_delete.plan(cat, bucket, keys)
    except (catalog.CatalogError, archive_delete.DeleteError, cost.PriceError) as error:
        typer.echo(f"Error: {printable(str(error))} Nothing was deleted.", err=True)
        return 1
    try:
        admin_s3 = admin(connection)
    except auth.AdminUnavailable as error:
        typer.echo(f"Error: {error} Nothing was deleted.", err=True)
        return 1
    _print_plan(deletion)
    if not _confirmed():
        typer.echo("Nothing was deleted.")
        return 1
    try:
        outcome = archive_delete.run(
            deletion, s3=connection.client("s3"), admin_s3=admin_s3, confirmed=True
        )
    except marker.MarkerError as error:
        typer.echo(f"{_marker_error(error)} Nothing was deleted.", err=True)
        return 1
    except archive_delete.DeleteError as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    return _print_outcome(outcome)


def delete_command(
    keys: Annotated[
        list[str],
        typer.Argument(
            help="The archived files' keys, such as data/trips/a.jpg.", show_default=False
        ),
    ],
) -> None:
    """Delete archived files from the archive for good, with their thumbnails, previews and
    catalog records. Shows what goes and the early-deletion charge, then asks you to type
    "delete". Needs a sign-in with MFA in the last 12 hours. Your local files are not touched."""
    code = run_delete(keys, status.overview, auth.admin_client)
    if code:
        raise typer.Exit(code=code)
