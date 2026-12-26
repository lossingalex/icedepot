# SPDX-License-Identifier: Apache-2.0
"""`icedepot delete-sign-in [CHOICE]`: how old the MFA sign-in may be for a delete
(specs/delete-sign-in). The choice is kept in the AWS account, not in the local settings."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

import typer

from icedepot import setup_guide
from icedepot.cli.main import _SIGN_IN_TEXT
from icedepot.core import auth, delete_limit, status


def _print_update() -> None:
    typer.echo(
        "Your AWS setup was made before there was a choice: deleting needs "
        f"{delete_limit.needs(delete_limit.OLD_SETUP)}. To choose, update it:"
    )
    typer.echo("  1. Save the new template: icedepot setup aws")
    for number, step in enumerate(setup_guide.update_steps(), start=2):
        typer.echo(f"  {number}. {step}")


def run_delete_sign_in(
    choice: str | None, connect: Callable[[], auth.Connection] = auth.connect
) -> int:
    """Show the choice, or change it. Returns the exit code."""
    if choice is not None and choice not in delete_limit.CHOICES:
        typer.echo(f"Error: {delete_limit.NOT_A_CHOICE}", err=True)
        return 1
    connection = connect()
    if connection.state is not auth.SignIn.READY or connection.identity is None:
        typer.echo(f"Error: {_SIGN_IN_TEXT[connection.state]}", err=True)
        return 1
    iam, arn = connection.sign_in_client("iam"), connection.identity.arn
    limit = delete_limit.read(iam, arn)
    if limit.state is delete_limit.State.OLD_SETUP:
        _print_update()
        return 0 if choice is None else 1
    if choice is not None:
        try:
            limit = delete_limit.choose(iam, arn, choice)
        except delete_limit.LimitError as error:
            typer.echo(f"Error: {error}", err=True)
            return 1
        typer.echo("Saved in your AWS account. It counts on every computer you use.")
    if limit.state is delete_limit.State.UNKNOWN:
        typer.echo("Error: AWS did not say what is chosen now.", err=True)
        return 1
    typer.echo(f"Deleting needs {delete_limit.needs(limit)}.")
    duration = status.sign_in_duration(connection)
    if duration is not None and (
        limit.choice == delete_limit.SESSION or delete_limit.ends_sooner(limit.choice, duration)
    ):
        typer.echo(duration.sentence)
    return 0


def delete_sign_in_command(
    choice: Annotated[
        str | None,
        typer.Argument(
            metavar="[1|3|7|14|30|session]",
            help="The number of days, or 'session' for as long as you are signed in.",
            show_default=False,
        ),
    ] = None,
) -> None:
    """Show or choose how long you can delete from the archive after a sign-in with MFA.

    1 day unless you choose otherwise. AWS keeps the choice and enforces it. A change needs a
    sign-in with your MFA code from the last 15 minutes. The longer the time, the longer somebody
    who uses this computer, or copied its sign-in, can delete your archive too.
    """
    code = run_delete_sign_in(choice)
    if code:
        raise typer.Exit(code=code)
