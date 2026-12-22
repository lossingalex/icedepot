# SPDX-License-Identifier: Apache-2.0
"""`icedepot remove-path KEY PATH`: take one other path of an archived file out of the
records (specs/remove-path). The archived file stays."""

from __future__ import annotations

from typing import Annotated

import typer

from icedepot.cli.main import _marker_error, _print_saved, _signed_in
from icedepot.core import catalog, marker, remove_path, status, sync
from icedepot.core.report import printable
from icedepot.web.app import OverviewProvider


def run_remove_path(
    key: str, path: str, yes: bool, overview: OverviewProvider = status.overview
) -> int:
    """Remove the path after the person confirms. Returns the exit code."""
    ready = _signed_in(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    try:
        with catalog.open_read_only() as cat:
            removal = remove_path.plan(cat, bucket, key, path)
        typer.echo(f"{printable(removal.path)} will no longer be recorded as a copy.")
        typer.echo(
            f"The archived file {printable(removal.key)} stays, with its path "
            f"{printable(removal.stored_path)}"
            + "".join(f" and {printable(other)}" for other in removal.other_paths)
            + ". Your local files are not touched."
        )
        if not yes and not typer.confirm("Remove this path from the records?", default=False):
            typer.echo("Nothing was changed.")
            return 1
        outcome = remove_path.run(removal, s3=ready.connection.client("s3"))
    except typer.Abort:
        typer.echo("Nothing was changed.")
        return 1
    except marker.MarkerError as error:
        typer.echo(f"{_marker_error(error)} Nothing was changed.", err=True)
        return 1
    except (catalog.CatalogError, remove_path.RemovePathError) as error:
        typer.echo(f"Error: {printable(str(error))}", err=True)
        return 1
    typer.echo(f"Removed the path {printable(removal.path)}. Record: {outcome.record_key}.")
    if outcome.merged is not None:
        for line in sync.merge_lines(outcome.merged):
            typer.echo(printable(line))
    if outcome.saved is not None:
        _print_saved(outcome.saved)
    for warning in outcome.warnings:
        typer.echo(f"Warning: {printable(warning)}", err=True)
    return 0


def remove_path_command(
    key: Annotated[str, typer.Argument(help="The archived file's key, such as data/trips/a.jpg.")],
    path: Annotated[
        str,
        typer.Argument(
            help="The other path to remove, as collection/path, such as phone/a.jpg. "
            "`icedepot delete KEY` lists them before it asks anything."
        ),
    ],
    yes: Annotated[bool, typer.Option("--yes", help="Remove without asking.")] = False,
) -> None:
    """Remove one recorded path of a file that was found in several places. The archived file
    and its other paths stay. Your local files are not touched."""
    code = run_remove_path(key, path, yes, status.overview)
    if code:
        raise typer.Exit(code=code)
