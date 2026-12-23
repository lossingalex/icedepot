# SPDX-License-Identifier: Apache-2.0
"""`icedepot move WHAT... TO`: show files and folders in another folder (specs/move-files).
The files in Deep Archive and on this computer are not touched."""

from __future__ import annotations

import os
from typing import Annotated

import typer

from icedepot.cli.main import _print_sync, _signed_in, format_size, plural
from icedepot.core import catalog, moves, places, status, sync
from icedepot.core.catalog import STATUS_VERIFIED, Catalog
from icedepot.core.report import printable
from icedepot.web.app import OverviewProvider

LISTED = 10


def split_places(
    cat: Catalog, bucket: str, texts: list[str]
) -> tuple[list[str], list[moves.Place]]:
    """The keys of the files and the folders that ``texts`` name. A name that ends with ``/``
    is a folder."""
    keys: list[str] = []
    folders: list[moves.Place] = []
    for text in texts:
        place = moves.parse(text)
        rows = cat.query(
            "SELECT key FROM objects WHERE bucket = ? AND status = ? "
            "AND place_collection = ? AND place_path = ?",
            (bucket, STATUS_VERIFIED, *place),
        )
        if rows and not text.endswith("/"):
            keys += [str(row[0]) for row in rows]
        else:
            folders.append(place)
    return keys, folders


def _print_plan(plan: moves.MovePlan) -> None:
    files = plural(len(plan.files), "file")
    typer.echo(f"{files}, {format_size(plan.size)}, will show in another folder:")
    for one in plan.files[:LISTED]:
        typer.echo(
            f"  {printable(places.join(*one.source))} -> {printable(places.join(*one.target))}"
        )
    if len(plan.files) > LISTED:
        typer.echo(f"  and {len(plan.files) - LISTED} more")
    if plan.renamed:
        typer.echo(f"A name was taken there, so {plural(len(plan.renamed), 'file')} got a number.")
    typer.echo(
        "This only changes how IceDepot sorts them, and the folders a restore saves them in. "
        "The files in Deep Archive and on this computer are not touched."
    )


def run_move(
    texts: list[str],
    to: str | None,
    yes: bool,
    overview: OverviewProvider = status.overview,
) -> int:
    """Move into ``to`` after the person confirms, or back where the files were archived from
    with None. Then sync the catalog. Returns the exit code."""
    if os.name == "nt":  # as in `icedepot folders`: a path may be typed with backslashes
        texts = [text.replace("\\", "/") for text in texts]
        to = None if to is None else to.replace("\\", "/")
    ready = _signed_in(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    s3 = ready.connection.client("s3")
    try:
        with catalog.open_read_only() as cat:
            keys, folders = split_places(cat, bucket, texts)
            if to is None:
                plan = moves.plan_back(cat, bucket, keys=keys, folders=folders)
            else:
                target = moves.folder(cat, bucket, moves.parse(to))
                plan = moves.plan(cat, bucket, target, keys=keys, folders=folders)
        if not plan.files:
            typer.echo(moves.Why.THERE_ALREADY.value)
            return 0
        _print_plan(plan)
        if not yes and not typer.confirm("Move them?", default=False):
            typer.echo("Nothing was moved.")
            return 1
        moves.run(plan, s3=s3)
    except typer.Abort:
        typer.echo("Nothing was moved.")
        return 1
    except (catalog.CatalogError, moves.MoveError) as error:
        typer.echo(f"Error: {printable(str(error))}", err=True)
        return 1
    typer.echo(f"Moved {plural(len(plan.files), 'file')}.")
    try:
        _print_sync(sync.sync(s3, bucket))
    except sync.SyncError as error:
        typer.echo(
            f"Warning: the catalog was not synced: {printable(str(error))}. The move is recorded "
            "in the bucket; run `icedepot sync` later.",
            err=True,
        )
    return 0


def move_command(
    what: Annotated[
        list[str],
        typer.Argument(
            help="The files and folders to move, as `icedepot folders` shows them, such as "
            "trips/Samui or phone/IMG_1.jpg."
        ),
    ],
    to: Annotated[
        str | None,
        typer.Option(
            "--to",
            help="The folder to show them in, such as family/2019. It is made if it does not "
            "exist. / puts a folder at the top, as a collection.",
        ),
    ] = None,
    back: Annotated[
        bool, typer.Option("--back", help="Show them again where they were archived from.")
    ] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Move without asking.")] = False,
) -> None:
    """Move files and folders into another folder of the archive. This changes how IceDepot
    sorts them, and the folders a restore saves them in: the files in Deep Archive and on this
    computer are not touched."""
    if (to is None) == (not back):
        raise typer.BadParameter("Say where to move them with --to, or use --back.")
    code = run_move(what, to, yes, status.overview)
    if code:
        raise typer.Exit(code=code)
