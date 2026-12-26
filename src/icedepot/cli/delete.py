# SPDX-License-Identifier: Apache-2.0
"""`icedepot delete KEY...` and `icedepot delete --place PLACE`: delete archived files, or a
folder, from the archive (specs/archive-delete).

Shows what will be deleted and the early-deletion charge, then asks the person to type
``delete``. There is no option to skip that question. The deletes go through the
``IceDepotAdmin`` role, which needs a recent sign-in with MFA (`icedepot delete-sign-in`); that
is checked before the question, so nobody confirms a delete that cannot be done. A folder whose
files all have another place needs neither: they stay in the archive, so a yes is enough.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Annotated, Any

import typer

from icedepot.cli.main import _marker_error, _print_saved, _signed_in, plural
from icedepot.cli.move import split_places
from icedepot.core import (
    archive_delete,
    auth,
    catalog,
    cost,
    marker,
    moves,
    place_delete,
    status,
    sync,
)
from icedepot.core.archive_job import format_size
from icedepot.core.report import printable
from icedepot.web.app import OverviewProvider

AdminClient = Callable[[auth.Connection], Any]

LISTED = 20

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
    _print_photos(deletion)


def _print_photos(deletion: archive_delete.DeletePlan, keys: set[str] | None = None) -> None:
    text = deletion.photos_text(keys)
    if text:
        typer.echo(text)


def _confirmed() -> bool:
    try:
        answer = typer.prompt(QUESTION, default="", show_default=False)
    except typer.Abort:
        return False
    return str(answer).strip() == archive_delete.CONFIRM_WORD


def _records(result: archive_delete.DeleteResult) -> str:
    if not result.records:
        return ""
    more = f" and {len(result.records) - 1} more" if len(result.records) > 1 else ""
    return f" Deletion record: {result.records[0]}{more}."


def _print_progress(deletes: bool, done: int, total: int) -> None:
    """A line for every 100 files, so a large folder does not look stuck."""
    if done and (done % 100 == 0 or done == total) and total > 1:
        typer.echo(f"{'Deleted' if deletes else 'Checked'} {done:,} of {total:,} files")


def _print_outcome(deletion: archive_delete.DeletePlan, outcome: archive_delete.Outcome) -> int:
    result = outcome.result
    for key in result.deleted:
        typer.echo(f"Deleted: {printable(key)}")
    typer.echo(
        f"Deleted {len(result.deleted)} file{'' if len(result.deleted) == 1 else 's'} and "
        f"{archive_delete.things(result.thumbs_removed)}.{_records(result)}"
    )
    _print_photos(deletion, result.gone)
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
    for key in result.moved:
        typer.echo(
            f"Not deleted: {printable(key)}. It was moved to another folder meanwhile.", err=True
        )
    if result.failed:
        typer.echo(f"Error: stopped at {printable(result.failed)}.", err=True)
        for key in result.not_done:
            typer.echo(f"Not deleted: {printable(key)}", err=True)
        return 1
    return 1 if result.moved else 0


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
    return _print_outcome(deletion, outcome)


def _print_places(wanted: place_delete.PlacePlan) -> None:
    leaving, staying = wanted.leaving, wanted.staying
    if leaving.items:
        typer.echo(
            f"{plural(len(leaving.items), 'file')}, {format_size(leaving.size)}, "
            f"leave{'s' if len(leaving.items) == 1 else ''} the archive of bucket "
            f"{wanted.bucket} for good:"
        )
        _print_lines(place_delete.leaving_lines(wanted))
        typer.echo(leaving.charge_text())
        typer.echo("This cannot be undone. Your local files are not touched.")
        _print_photos(leaving)
    if staying:
        typer.echo(
            f"{plural(len(staying), 'file')} {'is' if len(staying) == 1 else 'are'} in another "
            f"folder too, and stay{'s' if len(staying) == 1 else ''} in the archive there:"
        )
        _print_lines(place_delete.staying_lines(wanted))
    if wanted.uploading:
        typer.echo(f"Not deleted, still being uploaded: {plural(wanted.uploading, 'file')}.")
    if wanted.not_shown:
        typer.echo(
            f"Not deleted, their other path is too long to show: "
            f"{plural(wanted.not_shown, 'file')}."
        )


def _print_lines(lines: list[place_delete.Line]) -> None:
    for line in lines[:LISTED]:
        text = line.path
        if line.key:
            text += f" (moved here; the bucket holds it as {line.key})"
        if line.stays_at:
            text += f" -> stays at {line.stays_at}"
        typer.echo(f"  {printable(text)}")
        for note in line.notes:
            typer.echo(f"    {printable(note)}")
    if len(lines) > LISTED:
        typer.echo(f"  and {len(lines) - LISTED} more")


def _print_place_outcome(wanted: place_delete.PlacePlan, outcome: place_delete.Outcome) -> int:
    result = outcome.result
    if result is not None:
        typer.echo(
            f"Deleted {plural(len(result.deleted), 'file')} and "
            f"{archive_delete.things(result.thumbs_removed)}.{_records(result)}"
        )
        _print_photos(wanted.leaving, result.gone)
    if outcome.moved:
        typer.echo(
            f"Moved to another folder meanwhile, still archived: {plural(outcome.moved, 'file')}."
        )
    if wanted.staying:
        typer.echo(f"Taken out of the folder, still archived: {plural(outcome.stayed, 'file')}.")
    if outcome.merged is not None:
        for line in sync.merge_lines(outcome.merged):
            typer.echo(printable(line))
    if outcome.saved is not None:
        _print_saved(outcome.saved)
    for leftover in result.leftovers if result else ():
        typer.echo(
            f"Left in the bucket (a thumbnail or preview of a deleted file; delete it in the "
            f"S3 console when you like): {printable(leftover)}",
            err=True,
        )
    for warning in outcome.warnings:
        typer.echo(f"Warning: {printable(warning)}", err=True)
    if result is not None and result.failed:
        typer.echo(f"Error: stopped at {printable(result.failed)}.", err=True)
    if outcome.not_moved:
        typer.echo(
            f"Error: the files that stay are still in the folder: {printable(outcome.not_moved)}.",
            err=True,
        )
    if outcome.complete:
        return 0
    typer.echo("Run the same command again to go on with the rest.", err=True)
    return 1


def _yes() -> bool:
    try:
        return typer.confirm("Delete them from the folder?", default=False)
    except typer.Abort:
        return False


def run_delete_places(
    texts: list[str],
    overview: OverviewProvider = status.overview,
    admin: AdminClient = auth.admin_client,
) -> int:
    """Delete folders, or files where they are shown, after the person confirms. Returns the
    exit code."""
    if os.name == "nt":  # as in `icedepot folders`: a path may be typed with backslashes
        texts = [text.replace("\\", "/") for text in texts]
    ready = _signed_in(overview)
    if ready is None:
        return 1
    connection = ready.connection
    bucket = str(connection.bucket)
    s3 = connection.client("s3")
    _sync_before_plan(s3, bucket)
    admin_s3 = None
    try:
        with catalog.open_read_only() as cat:
            keys, folders = split_places(cat, bucket, texts)
            wanted = place_delete.plan(cat, bucket, folders=folders, keys=keys)
        if wanted.leaving.items:
            admin_s3 = admin(connection)
    except (
        catalog.CatalogError,
        archive_delete.DeleteError,
        moves.MoveError,
        cost.PriceError,
        auth.AdminUnavailable,
    ) as error:
        typer.echo(f"Error: {printable(str(error))} Nothing was deleted.", err=True)
        return 1
    _print_places(wanted)
    if not (_confirmed() if wanted.leaving.items else _yes()):
        typer.echo("Nothing was deleted.")
        return 1
    try:
        outcome = place_delete.run(
            wanted, s3=s3, admin_s3=admin_s3, confirmed=True, progress=_print_progress
        )
    except marker.MarkerError as error:
        typer.echo(f"{_marker_error(error)} Nothing was deleted.", err=True)
        return 1
    except (archive_delete.DeleteError, catalog.CatalogError) as error:
        typer.echo(f"Error: {printable(str(error))}", err=True)
        return 1
    return _print_place_outcome(wanted, outcome)


def delete_command(
    keys: Annotated[
        list[str] | None,
        typer.Argument(
            help="The archived files' keys, such as data/trips/a.jpg.", show_default=False
        ),
    ] = None,
    place: Annotated[
        list[str] | None,
        typer.Option(
            "--place",
            help="A folder or a file as `icedepot folders` shows it, such as trips/Samui. Can be "
            "given several times. A file that is in another folder too stays in the archive.",
        ),
    ] = None,
) -> None:
    """Delete archived files from the archive for good, with their thumbnails, previews and
    catalog records. Shows what goes and the early-deletion charge, then asks you to type
    "delete". Needs a recent sign-in with MFA: `icedepot delete-sign-in`
    says how recent. Your local files are not touched."""
    if bool(keys) == bool(place):
        raise typer.BadParameter("Give the keys of the files, or a folder with --place.")
    if place:
        code = run_delete_places(place, status.overview, auth.admin_client)
    else:
        code = run_delete(keys or [], status.overview, auth.admin_client)
    if code:
        raise typer.Exit(code=code)
