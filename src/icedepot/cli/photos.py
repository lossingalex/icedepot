# SPDX-License-Identifier: Apache-2.0
"""`icedepot photos`: import from Apple Photos on macOS (specs/apple-photos-import).

The import exports a chunk of Photos items into a new staging folder, archives it with the
normal archive flow, then adds the items whose files are all verified to the Photos album
"IceDepot: archived", where the user deletes them. Then it removes the copies it exported
that the archive verified from that new chunk folder (unless --keep-staging). Nothing in
Photos is ever deleted, moved or changed, apart from adding items to that album.
"""

from __future__ import annotations

import os
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated

import typer

from icedepot.core import catalog, config, destination, photos_import, plan, report, scanner, status
from icedepot.core.photos_import import PhotosError, PhotosLibrary
from icedepot.core.report import printable

photos_app = typer.Typer(
    help="Import from Apple Photos (macOS): archive albums or dates, then delete them in Photos "
    "yourself.",
    no_args_is_help=True,
)


def open_library() -> PhotosLibrary:
    """The user's Photos library through osxphotos. Raises PhotosError. Replaced in tests."""
    from icedepot.integrations import apple_photos

    return apple_photos.open_library()


def disk_free(path: Path) -> int:
    return shutil.disk_usage(path).free


def _now() -> datetime:
    return datetime.now(UTC)


def _library() -> PhotosLibrary | None:
    try:
        return open_library()
    except PhotosError as error:
        typer.echo(f"Error: {error}", err=True)
        typer.echo("Nothing was exported and nothing was changed.", err=True)
        return None


@photos_app.command("albums")
def albums_command() -> None:
    """List the albums of the Photos library with their number of items."""
    library = _library()
    if library is None:
        raise typer.Exit(code=1)
    from icedepot.cli import main as cli

    albums = sorted(library.albums(), key=lambda album: album.name.casefold())
    if not albums:
        typer.echo("The Photos library has no album.")
        return
    for album in albums:
        typer.echo(f"{printable(album.name)}: {cli.plural(album.count, 'item')}")


def _parse_day(text: str | None, option: str) -> date | None:
    if text is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise PhotosError(f"{option} takes a date such as 2019-07-14, not {text!r}.") from None


def _print_summary(summary: photos_import.Summary, chunk: list[photos_import.PhotoItem]) -> None:
    from icedepot.cli import main as cli

    typer.echo(
        f"Selected: {cli.plural(summary.items, 'item')}, about "
        f"{cli.format_size(summary.size)}, of which {cli.plural(summary.live, 'Live Photo')} "
        f"(still and video kept together), {cli.plural(summary.raw, 'RAW+JPEG pair')} "
        f"(both files kept together) and {summary.cloud_only} only in iCloud "
        "(downloaded during the export)."
    )
    size = sum(item.size for item in chunk)
    typer.echo(f"This chunk: {cli.plural(len(chunk), 'item')}, about {cli.format_size(size)}.")
    if len(chunk) < summary.items:
        typer.echo(f"{cli.plural(summary.items - len(chunk), 'item')} will wait for the next run.")


def _print_edited(count: int, edited: bool) -> None:
    from icedepot.cli import main as cli

    if not count or edited:
        return
    typer.echo(
        f"Edited in Photos: {cli.plural(count, 'item')}. The archive keeps the original and the "
        "edits as an .AAE file, not the edited picture. Add --edited to keep that too."
    )


def _print_bursts(bursts: list[photos_import.PhotoItem]) -> None:
    from icedepot.cli import main as cli

    if not bursts:
        return
    typer.echo(
        f"Left out: {cli.plural(len(bursts), 'burst')}. Photos keeps the other frames of a "
        "burst hidden and IceDepot cannot export them, so bursts stay in Photos and are never "
        "put in the album. To archive them, export them from Photos yourself and archive "
        "that folder with `icedepot archive`."
    )


def run_import(
    selection: photos_import.Selection,
    *,
    chunk_gb: float = photos_import.DEFAULT_CHUNK_GB,
    staging: Path | None = None,
    edited: bool = False,
    into: str = photos_import.DEFAULT_FOLDER,
    dry_run: bool = False,
    yes: bool = False,
    keep_staging: bool = False,
) -> int:
    """Export a chunk, archive it and add the archived items to the album. Exit code.

    Unless ``keep_staging``, the exported copies that the archive verified are then removed
    from the new chunk folder. The originals in Photos are never touched.
    """
    from icedepot.cli import main as cli

    try:
        into = destination.exact(Path(), into)
    except plan.PlanError as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    library = _library()
    if library is None:
        return 1
    try:
        chosen = photos_import.select(
            library.items(), selection, library.albums(), datetime.now().date()
        )
    except PhotosError as error:
        typer.echo(f"Error: {error}", err=True)
        typer.echo("Nothing was exported and nothing was changed.", err=True)
        return 1
    chosen, bursts = photos_import.split_bursts(chosen)
    _print_bursts(bursts)
    if not chosen:
        typer.echo(
            f"No item to import: nothing matches, or every match is already in the album "
            f'"{photos_import.ARCHIVED_ALBUM}".'
        )
        return 0
    chosen = photos_import.failed_last(chosen, photos_import.read_failures(config.data_dir()))
    chunk = photos_import.take_chunk(chosen, int(chunk_gb * photos_import.GB))
    summary = photos_import.summarize(chosen)
    _print_summary(summary, chunk)
    _print_edited(summary.edited, edited)
    if dry_run:
        typer.echo("")
        typer.echo("Dry run: nothing was exported, archived or changed in Photos.")
        return 0
    staging = Path(os.path.abspath(staging or config.data_dir() / photos_import.STAGING_FOLDER))
    try:
        photos_import.check_staging(staging)
        staging.mkdir(parents=True, exist_ok=True)
        photos_import.check_space(disk_free(staging), sum(item.size for item in chunk))
    except (PhotosError, OSError) as error:
        typer.echo(f"Error: {error}", err=True)
        typer.echo("Nothing was exported and nothing was changed.", err=True)
        return 1
    ready = cli._ready_to_upload(status.overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    try:
        folder = photos_import.new_chunk_folder(staging, _now())
    except (PhotosError, OSError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    typer.echo("")
    typer.echo(f"Exporting to {folder} (originals in iCloud are downloaded first)...")

    def progress(number: int, one: photos_import.Exported) -> None:
        state = "exported" if one.problem is None else f"not exported: {one.problem}"
        typer.echo(f"[{number}/{len(chunk)}] {printable(one.item.filename)}: {state}")

    exported = photos_import.export_chunk(library, chunk, folder, edited=edited, progress=progress)
    if not any(one.files for one in exported):
        typer.echo("")
        typer.echo("Error: no item could be exported, so nothing was archived.", err=True)
        _remember([one.item.uuid for one in exported], [])
        _print_staging(folder)
        return 1
    typer.echo("")
    # Leaving out a sidecar or the video of a Live Photo would break the item, so the person's
    # rules for folders do not count here.
    code = cli.run_archive(
        folder, False, into, [], yes=yes, overview=status.overview, use_settings_rules=False
    )
    decision = _decide(folder, into, bucket, exported)
    if decision is None:
        _print_staging(folder)
        return 1
    refused = _add_to_album(library, decision)
    _print_left_out(decision)
    failed = photos_import.failed_items(exported, decision)
    if refused is None:  # the album step failed for all of them: they are not to blame
        _remember(failed, [])
    else:
        done = [one.item.uuid for one in decision.add if one.item.uuid not in refused]
        _remember([*failed, *sorted(refused)], done)
    if keep_staging:
        _print_staging(folder)
    else:
        _clean_staging(folder, decision)
    if len(chunk) < len(chosen):
        typer.echo("Run the same command again to export and archive the next chunk.")
    return 1 if code or decision.left_out or refused is None or refused else 0


def _decide(
    folder: Path, into: str, bucket: str, exported: list[photos_import.Exported]
) -> photos_import.AlbumDecision | None:
    """Which items the safe-to-delete report clears for the album; None if it failed."""
    try:
        listing = scanner.scan(folder)
        with catalog.open_read_only() as archive_catalog:
            result = report.build(listing, into, archive_catalog, bucket)
    except (catalog.CatalogError, scanner.ScanError) as error:
        typer.echo("")
        typer.echo(
            f"Error: could not check which items are archived: {error} No item was added to "
            f'the album "{photos_import.ARCHIVED_ALBUM}".',
            err=True,
        )
        return None
    safe = {item.rel_path for item in result.safe}
    return photos_import.album_decision(exported, safe)


def _remember(failed: list[str], done: list[str]) -> None:
    """Try ``failed`` after the other items next time."""
    try:
        photos_import.save_failures(config.data_dir(), failed, done)
    except OSError as error:
        typer.echo(
            f"Warning: could not save which items failed ({error}), so the next run tries "
            "them first again.",
            err=True,
        )


def _add_to_album(library: PhotosLibrary, decision: photos_import.AlbumDecision) -> set[str] | None:
    """Add the decided items; the uuids Photos did not take, or None when the step failed."""
    from icedepot.cli import main as cli

    album = photos_import.ARCHIVED_ALBUM
    if not decision.add:
        return set()
    typer.echo("")
    try:
        not_added = set(library.add_to_album([one.item.uuid for one in decision.add], album))
    except PhotosError as error:
        typer.echo(f"Error: {error}", err=True)
        typer.echo(
            "The items are archived; run the same command again to add them to the album.",
            err=True,
        )
        return None
    added = [one for one in decision.add if one.item.uuid not in not_added]
    if added:
        typer.echo(f'Added {cli.plural(len(added), "item")} to the Photos album "{album}".')
    if not_added:
        typer.echo(
            f"Photos did not add {cli.plural(len(not_added), 'item')} to the album (a shared "
            "item, or one not saved to the library); keep them in Photos:",
            err=True,
        )
        for one in decision.add:
            if one.item.uuid in not_added:
                typer.echo(f"  {printable(one.item.filename)}", err=True)
    if added:
        typer.echo(
            "Delete them in Photos yourself when you are ready: deleting there also removes "
            "them from iCloud on every device. IceDepot never deletes them."
        )
    return not_added


def _print_left_out(decision: photos_import.AlbumDecision) -> None:
    from icedepot.cli import main as cli

    if not decision.left_out:
        return
    typer.echo("")
    typer.echo(
        f"Not added to the album ({cli.plural(len(decision.left_out), 'item')}, keep them in "
        "Photos):"
    )
    for one, reason in decision.left_out:
        typer.echo(f"  {printable(one.item.filename)}: {reason}")


def _clean_staging(folder: Path, decision: photos_import.AlbumDecision) -> None:
    """Remove the verified copies from the chunk folder and say what is left."""
    from icedepot.cli import main as cli

    typer.echo("")
    try:
        cleanup = photos_import.remove_staged_copies(folder, decision)
    except PhotosError as error:
        typer.echo(f"Error: {error}", err=True)
        _print_staging(folder)
        return
    if cleanup.removed:
        typer.echo(
            f"Removed {cli.plural(len(cleanup.removed), 'exported file')} "
            "from the staging folder: each one is verified in the archive. The originals "
            "stay in Photos."
        )
    if cleanup.folder_removed:
        typer.echo(f"The staging folder {folder} is empty, so it was removed too.")
        return
    typer.echo(
        f"Kept in {folder} ({cli.plural(len(cleanup.kept), 'file')}), because "
        "they are not all verified in the archive:"
        if cleanup.kept
        else f"The staging folder {folder} still holds files IceDepot did not export."
    )
    for rel, reason in cleanup.kept:
        typer.echo(f"  {printable(rel)}: {reason}")


def _print_staging(folder: Path) -> None:
    typer.echo("")
    typer.echo(
        f"The staging folder {folder} only holds copies exported from Photos. Once their "
        "items are in the album, you can delete it to free space. IceDepot did not delete "
        "anything."
    )


@photos_app.command("import")
def import_command(
    album: Annotated[
        list[str] | None,
        typer.Option("--album", help="Only items of this album (repeat for more albums)."),
    ] = None,
    start: Annotated[
        str | None, typer.Option("--from", help="Only items taken on or after this date.")
    ] = None,
    end: Annotated[
        str | None, typer.Option("--to", help="Only items taken on or before this date.")
    ] = None,
    older_than: Annotated[
        int | None,
        typer.Option("--older-than", min=0, help="Only items taken more than N years ago."),
    ] = None,
    chunk_gb: Annotated[
        float,
        typer.Option(
            "--chunk-gb",
            min=0.1,
            help="Export and archive at most this many gigabytes per run (at least one item).",
        ),
    ] = photos_import.DEFAULT_CHUNK_GB,
    staging: Annotated[
        Path | None,
        typer.Option(
            "--staging",
            help="Folder for the exported copies. Default: photos-staging in the app data folder.",
        ),
    ] = None,
    edited: Annotated[
        bool,
        typer.Option(
            "--edited",
            help="Also export the edited version of edited items (the edits themselves are "
            "always kept, as an .AAE file).",
        ),
    ] = False,
    into: Annotated[
        str,
        typer.Option(
            "--folder",
            "--collection",
            help="The folder in the archive, such as photo/apple.",
        ),
    ] = photos_import.DEFAULT_FOLDER,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Show what would be imported; export nothing."),
    ] = False,
    yes: Annotated[
        bool, typer.Option("--yes", help="Upload without asking for confirmation.")
    ] = False,
    keep_staging: Annotated[
        bool,
        typer.Option(
            "--keep-staging",
            help="Keep the exported copies in the staging folder. By default IceDepot removes "
            "the copies it exported once they are verified in the archive (never the "
            "originals in Photos).",
        ),
    ] = False,
) -> None:
    """Export Photos items, archive them, then add them to the album "IceDepot: archived" so
    you can delete them in Photos. Live Photos keep their still and video together."""
    try:
        selection = photos_import.Selection(
            albums=tuple(album or ()),
            start=_parse_day(start, "--from"),
            end=_parse_day(end, "--to"),
            older_than=older_than,
        )
    except PhotosError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    code = run_import(
        selection,
        chunk_gb=chunk_gb,
        staging=staging,
        edited=edited,
        into=into,
        dry_run=dry_run,
        yes=yes,
        keep_staging=keep_staging,
    )
    if code:
        raise typer.Exit(code=code)
