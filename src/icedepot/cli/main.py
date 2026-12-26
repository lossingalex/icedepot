# SPDX-License-Identifier: Apache-2.0
"""The `icedepot` command."""

import asyncio
import errno
import json
import logging
import os
import shutil
import signal
import socket
import sys
import threading
import time
import webbrowser
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, TextIO

import typer
import uvicorn

from icedepot import setup_guide
from icedepot.core import (
    archive,
    archive_job,
    audit,
    auth,
    awake,
    browse,
    bucket_files,
    catalog,
    chunks,
    config,
    cost,
    destination,
    health,
    marker,
    media,
    pacing,
    places,
    plan,
    preview_cache,
    previews,
    readme,
    rebuild,
    report,
    rules,
    s3_folders,
    scanner,
    search,
    service,
    share,
    snapshot,
    status,
    storage,
    sync,
    totals,
)
from icedepot.web.app import OverviewProvider, create_app
from icedepot.web.runner import ArchiveRunner
from icedepot.web.settings import (
    DEFAULT_PORT,
    FRIENDLY_HOST,
    LOOPBACK_HOST,
    LOOPBACK_IPV6,
    ServerSettings,
    every_browser_knows_the_name,
)

app = typer.Typer(
    name="icedepot",
    help="IceDepot: archive photos and files to Amazon S3 Glacier Deep Archive. "
    "Never deletes your local files.",
    add_completion=False,
    no_args_is_help=False,
)
setup_app = typer.Typer(
    help="Set up IceDepot in your AWS account (once).", add_completion=False, no_args_is_help=True
)
app.add_typer(setup_app, name="setup")
service_app = typer.Typer(
    help="Run IceDepot in the background on macOS or Windows, so uploads go on after the "
    "terminal closes.",
    add_completion=False,
    no_args_is_help=True,
)
app.add_typer(service_app, name="service")


class PreviewSize(StrEnum):
    """The photo preview sizes ``archive --preview-size`` offers (media.PHOTO_PREVIEW_SIZES)."""

    SMALL = "512"
    LARGE = "1024"


class ClipLength(StrEnum):
    """The clip lengths ``archive --clip-length`` offers (media.CLIP_LENGTHS)."""

    SHORT = "5"
    LONG = "10"


def bind_socket(port: int, host: str = LOOPBACK_HOST) -> socket.socket:
    """Open a listening socket on 127.0.0.1, or on the other loopback address. Port 0 picks a
    free port.

    Raises OSError if the port is taken.
    """
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # Refuse to share the port with another program (Windows only).
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Allow a quick restart on the same port; a port in active use is still refused.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    sock.set_inheritable(True)
    return sock


def bind_ipv6(port: int) -> tuple[list[socket.socket], bool]:
    """The same port on ::1, which browsers try too for a ``localhost`` name. Then whether the
    name is safe to use: not when another program has that port, since it would get the token."""
    try:
        return [bind_socket(port, LOOPBACK_IPV6)], True
    except OSError as error:
        # Anything else means that this computer has no ::1, so browsers use 127.0.0.1.
        taken = (errno.EADDRINUSE, errno.EACCES, getattr(errno, "WSAEADDRINUSE", None))
        return [], error.errno not in taken


def make_runner(overview: OverviewProvider = status.overview) -> ArchiveRunner:
    """The archive run of the server. Kept separate so tests can replace it."""
    return ArchiveRunner(overview)


SHUTDOWN_S = 10  # how long the server waits for pages still loading when it stops


def _no_cut_short_page(record: logging.LogRecord) -> bool:
    """A page cut short because the server stops is no error, so its trace is not shown."""
    return not (record.exc_info and isinstance(record.exc_info[1], asyncio.CancelledError))


def make_server(
    settings: ServerSettings,
    overview: OverviewProvider = status.overview,
    runner: ArchiveRunner | None = None,
) -> uvicorn.Server:
    config = uvicorn.Config(
        create_app(settings, overview, runner=runner),
        log_level="warning",
        access_log=False,
        server_header=False,
        date_header=False,
        # A page still loading, or a paused video, must not hold up the end of an upload.
        timeout_graceful_shutdown=SHUTDOWN_S,
    )
    logging.getLogger("uvicorn.error").addFilter(_no_cut_short_page)
    return uvicorn.Server(config)


def open_browser_when_started(server: uvicorn.Server, url: str) -> threading.Thread:
    def wait_then_open() -> None:
        while not server.started and not server.should_exit:
            time.sleep(0.05)
        if server.started:
            webbrowser.open(url)

    thread = threading.Thread(target=wait_then_open, name="icedepot-browser", daemon=True)
    thread.start()
    return thread


def run_server(server: uvicorn.Server, socks: list[socket.socket]) -> None:
    """Run until Ctrl+C. Kept separate so tests can replace it."""
    server.run(sockets=socks)


class Terminated(KeyboardInterrupt):
    """The system asked IceDepot to stop (SIGTERM): at logout, at shutdown, or launchd."""


@contextmanager
def stops_like_ctrl_c() -> Iterator[None]:
    """Let SIGTERM end the server as Ctrl+C does, instead of ending the process on the spot with
    the archive lock still in the bucket."""
    if threading.current_thread() is not threading.main_thread():
        yield  # only the main thread may set a signal's handler
        return

    def stop(*_: object) -> None:
        raise Terminated

    before = signal.signal(signal.SIGTERM, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, before)


RUN_WAIT_STEP_S = 0.5
READ_WAIT_S = 10.0


def end_page_run(runner: ArchiveRunner, limit: float | None = None) -> None:
    """After the server stops, let a page run end cleanly before IceDepot exits.

    The run stops after the current file, writes the manifest of what is verified, finishes
    its batch and releases the bucket lock. Ctrl+C again quits at once: the next archive run
    then finishes the records, and the lock clears by itself. After ``limit`` seconds the file
    under way is cut short and only the lock is given back: the system does not wait longer.
    """
    writing, uploads = runner.writing, runner.at_upload
    runner.stop()
    if not runner.busy:
        return
    if not writing:
        typer.echo("The reading is not finished. IceDepot goes on with it the next time it starts.")
        with suppress(KeyboardInterrupt):
            runner.wait(READ_WAIT_S)
        return
    if uploads:
        typer.echo(
            "An archive run is still going. It stops after the current file, then writes its "
            "records and releases the bucket lock. Press Ctrl+C again to quit at once."
        )
    else:
        typer.echo(
            "A catalog sync, an audit or a delete is still going, and IceDepot waits for its "
            "end. A delete stops after the files under way. "
            "Press Ctrl+C again to quit at once."
        )
    until = None if limit is None else time.monotonic() + limit
    minutes = int(marker.LOCK_DURATION.total_seconds() // 60)
    try:
        while not runner.wait(RUN_WAIT_STEP_S):
            if until is not None and time.monotonic() >= until:
                raise Terminated
    except Terminated:
        runner.give_lock_back()
        typer.echo("The system does not wait longer: IceDepot stopped in the middle of its work.")
        if uploads:
            typer.echo("Archive the same folder again to carry on.")
        return
    except KeyboardInterrupt:
        if not uploads:
            typer.echo(
                "Quit before the catalog sync, the audit or the delete ended. Start it again later."
            )
            return
        typer.echo(
            "Quit before the archive run ended. The next archive run finishes its records, "
            f"and the bucket lock clears by itself within {minutes} minutes "
            "(or run `icedepot unlock`)."
        )
        return
    if uploads:
        typer.echo("The archive run stopped. Archive the same folder again to carry on.")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"icedepot {version('icedepot')}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            help="Show the version and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Start IceDepot. With no command, does the same as `icedepot serve`."""
    if ctx.invoked_subcommand is None:
        serve(no_browser=False, port=None, background=False)


@app.command()
def serve(
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Print the link but do not open a browser.")
    ] = False,
    port: Annotated[
        int | None,
        typer.Option(
            "--port",
            min=0,
            max=65535,
            help=f"Port on 127.0.0.1 (default: {DEFAULT_PORT}, or a random free one when that is "
            "taken; 0: a random free one).",
        ),
    ] = None,
    background: Annotated[
        bool,
        typer.Option(
            "--background",
            help="Run as the background service: no browser, and the link is saved for "
            "`icedepot service open` instead of printed.",
        ),
    ] = False,
    data_dir: Annotated[
        str | None,
        typer.Option(
            "--data-dir",
            hidden=True,
            help="The app data folder, for the Windows scheduled task (which cannot set "
            "environment variables).",
        ),
    ] = None,
) -> None:
    """Start the local web interface on 127.0.0.1 and open it in the browser."""
    if data_dir:
        os.environ[config.DATA_DIR_VARIABLE] = data_dir
    if background and (sys.stdout is None or sys.stderr is None):
        # pythonw (the Windows scheduled task) has no console: write to the log file.
        with suppress(OSError):
            sys.stdout = sys.stderr = service.background_output()
    try:
        try:
            sock = bind_socket(DEFAULT_PORT if port is None else port)
        except OSError:
            if port is not None:
                raise
            typer.echo(f"Port {DEFAULT_PORT} is in use, so this run has another one.")
            sock = bind_socket(port := 0)
    except OSError as error:
        typer.echo(
            f"Error: cannot listen on 127.0.0.1 port {port}: {error.strerror or error}", err=True
        )
        typer.echo("Choose another port with --port, or leave it out to use a free one.", err=True)
        raise typer.Exit(code=1) from None

    with stops_like_ctrl_c():
        _serve(sock, no_browser=no_browser, background=background)
    typer.echo("IceDepot stopped.")


def _serve(sock: socket.socket, *, no_browser: bool, background: bool) -> None:
    """Run the server on ``sock`` until it is stopped, then end its work."""
    port = sock.getsockname()[1]
    ipv6, name_is_safe = bind_ipv6(port)
    socks = [sock, *ipv6]
    settings = ServerSettings(port=port, friendly=name_is_safe and every_browser_knows_the_name())
    runner = make_runner()
    server = make_server(settings, runner=runner)
    limit: float | None = None
    try:
        runner.load()
        if background:
            saved = _save_link(settings.launch_url)
            typer.echo(f"IceDepot {version('icedepot')} is running in the background.")
            if saved:
                typer.echo("Open it with `icedepot service open`.")
        else:
            typer.echo(
                f"IceDepot {version('icedepot')} is running. Open this link in your browser:"
            )
            typer.echo(f"  {settings.launch_url}")
            if settings.friendly:
                typer.echo(
                    f"If your browser cannot find it, put {LOOPBACK_HOST} in place of "
                    f"{FRIENDLY_HOST}."
                )
            elif name_is_safe:
                typer.echo(f"Or, in Chrome or Firefox: {settings.friendly_url}")
            typer.echo("The link works only for this run. Press Ctrl+C to stop.")
            if not no_browser:
                open_browser_when_started(server, settings.launch_url)
        run_server(server, socks)
    except Terminated:
        limit = service.STOP_SECONDS
    except KeyboardInterrupt:
        pass  # Ctrl+C is how the server is stopped; Uvicorn raises it again once stopped
    finally:
        for one in socks:
            one.close()
        if background:
            _save_link("")
    end_page_run(runner, limit)


def _save_link(url: str) -> bool:
    try:
        service.save_link(url)
    except OSError as error:
        typer.echo(f"Error: cannot save the link: {error.strerror or error}", err=True)
        return False
    return True


def _supported_only() -> None:
    if not service.supported():
        typer.echo(f"Error: {service.NOT_SUPPORTED}", err=True)
        raise typer.Exit(code=1)


@service_app.command("install")
def service_install() -> None:
    """Start IceDepot now and at each login, in the background (macOS and Windows)."""
    _supported_only()
    try:
        where = service.install()
    except service.ServiceError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(f"IceDepot now runs in the background, now and at each login ({where}).")
    typer.echo("Open it with `icedepot service open`. Uploads started there go on after")
    typer.echo("you close the terminal. `icedepot service uninstall` stops it.")


@service_app.command("uninstall")
def service_uninstall() -> None:
    """Stop the background service and remove it (its LaunchAgent or scheduled task)."""
    _supported_only()
    try:
        removed = service.uninstall()
    except service.ServiceError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    _save_link("")
    if removed:
        typer.echo("The background service is stopped and removed.")
    else:
        typer.echo("The background service was not installed.")


@service_app.command("status")
def service_status() -> None:
    """Say whether the background service is installed and running."""
    _supported_only()
    state = service.status()
    if not state.installed:
        typer.echo("The background service is not installed (`icedepot service install`).")
    elif state.running:
        typer.echo("The background service is installed and running.")
    else:
        typer.echo("The background service is installed but not running.")
        typer.echo(f"See {service.log_path()}, or run `icedepot service install` again.")


@service_app.command("open")
def service_open() -> None:
    """Open the page of the background service in the browser."""
    _supported_only()
    url = service.saved_link()
    if url is None:
        typer.echo(
            "Error: the background service is not running. Run `icedepot service install` first.",
            err=True,
        )
        raise typer.Exit(code=1)
    webbrowser.open(url)
    typer.echo("Opened IceDepot in your browser.")


def _print_steps(steps: list[setup_guide.Step]) -> None:
    for number, step in enumerate(steps, start=1):
        typer.echo(f"{number}. {step.title}.")
        typer.echo(f"   {step.detail}")


def _same_content(path: Path, content: bytes) -> bool:
    try:
        return path.is_file() and path.read_bytes() == content
    except OSError:
        return False


@setup_app.command("aws")
def setup_aws(
    region: Annotated[
        str | None,
        typer.Option(
            "--region", help="Region of your archive, such as us-east-1. Saved for next time."
        ),
    ] = None,
    output: Annotated[
        Path,
        typer.Option("--output", help="Where to save the template. Never overwrites a file."),
    ] = Path(setup_guide.TEMPLATE_NAME),
) -> None:
    """Save the setup template and print the steps to create it on AWS's own pages.

    Makes no AWS call and never asks for a password.
    """
    if region is not None:
        try:
            config.validate_region(region)
            config.load()  # settings that cannot be read are said before anything is written
        except config.ConfigError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(code=1) from None
    template = setup_guide.template_bytes()
    try:
        with output.open("xb") as handle:
            handle.write(template)
        typer.echo(f"Setup template saved to {output}. Upload it in step 4.")
    except FileExistsError:
        if not _same_content(output, template):
            typer.echo(f"{output} already exists. IceDepot never overwrites it.", err=True)
            typer.echo("Use that file, or choose another name with --output.", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(f"The setup template is already saved in {output}. Upload it in step 4.")
    except OSError as error:
        typer.echo(f"Error: cannot write {output}: {error.strerror or error}", err=True)
        raise typer.Exit(code=1) from None
    if region is not None:
        chosen = region
        config.change(lambda now: replace(now, region=chosen))
        typer.echo(f"Region {region} saved in {config.data_dir() / config.CONFIG_FILE}.")
    typer.echo("Is the stack there already? Do not create it again, update it:")
    typer.echo(f"   {setup_guide.UPDATE_SETUP}")
    typer.echo("IceDepot never asks for your AWS password: you type it only on AWS's own pages.")
    typer.echo("")
    typer.echo(f"Warning: {setup_guide.FREE_PLAN_TITLE}.")
    typer.echo(f"   {setup_guide.FREE_PLAN}")
    typer.echo(f"   {setup_guide.AWS_PLANS}")
    typer.echo("")
    typer.echo(setup_guide.NEW_ACCOUNT_TITLE)
    typer.echo(f"   {setup_guide.NEW_ACCOUNT}")
    typer.echo(f"   {setup_guide.AWS_SIGN_UP}")
    typer.echo("")
    _print_steps(setup_guide.steps())


_SIGN_IN_TEXT = {
    auth.SignIn.NOT_SIGNED_IN: "Not signed in to AWS.",
    auth.SignIn.OFFLINE: "AWS cannot be reached. Check your internet connection.",
    auth.SignIn.ROOT: "Signed in as the root user. IceDepot never uses it: sign in as your "
    "everyday IceDepot user.",
    auth.SignIn.SETUP_MISSING: "Signed in, but the IceDepot setup is not done in this account "
    "yet, or this user may not use it. Run `icedepot setup aws`. If it stopped after an update of "
    f"the setup, the update probably changed the user name: {setup_guide.USER_NAME_CHANGED}",
}


def _archived_line(bucket: str | None) -> str:
    """What the local catalog holds of the archive, in one line; empty when it holds nothing."""
    try:
        with catalog.open_read_only() as cat:
            found = totals.archive_totals(cat, bucket or cat.last_bucket())
    except catalog.CatalogError as error:
        return f"The local catalog cannot be read: {error}"
    if not found.files:
        return ""
    price = "" if found.per_month is None else f", {cost.format_money(found.per_month)} a month"
    return (
        f"Archived: {plural(found.files, 'file')}, {format_size(found.bytes)}, in "
        f"{plural(found.collections, 'main folder')}{price}."
    )


def run_status(
    overview: OverviewProvider = status.overview,
    mfa_on: Callable[[auth.Connection], bool | None] = status.mfa_on,
) -> int:
    """Print what is archived, the sign-in and the bucket health. Returns the exit code. Kept
    separate for tests."""
    result = overview()
    connection = result.connection
    archived = _archived_line(connection.bucket)
    if archived:
        typer.echo(archived)
    if connection.state is auth.SignIn.READY and connection.identity is not None:
        typer.echo(
            f"Signed in to AWS account {connection.identity.account_id} as "
            f"{connection.identity.name}. Region {connection.region}, bucket {connection.bucket}."
        )
        duration = result.sign_in_duration
        if duration is not None:
            typer.echo(duration.sentence)
            if duration.advice:
                typer.echo(f"    {duration.advice}")
        mfa = mfa_on(connection)
        if mfa is not None:
            typer.echo(f"MFA is {'on' if mfa else 'not on yet'} for your IceDepot user.")
    else:
        typer.echo(_SIGN_IN_TEXT[connection.state])
        if connection.detail:
            typer.echo(connection.detail)
        if connection.state is auth.SignIn.NOT_SIGNED_IN:
            typer.echo("")
            _print_steps(setup_guide.sign_in_steps())
        return 1
    if result.lock is not None and not result.lock.expired(datetime.now(UTC)):
        typer.echo(
            f"The archive is locked by {result.lock.device} since "
            f"{marker.local_time(result.lock.since)}, until "
            f"{marker.local_time(result.lock.expires)} unless renewed "
            "(`icedepot unlock` removes the lock)."
        )
    for check in result.results:
        typer.echo(f"[{check.status.value}] {check.title}")
        if check.advice:
            typer.echo(f"    {check.advice}")
    if health.has_problem(result.results):
        return 1
    typer.echo("Your bucket is healthy.")
    return 0


@app.command("status")
def status_command() -> None:
    """Show what is archived, who is signed in to AWS, and check the bucket. Only reads."""
    code = run_status(status.overview)
    if code:
        raise typer.Exit(code=code)


def format_size(size: int) -> str:
    """Decimal units, as AWS bills them: 1 GB = 10^9 bytes."""
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1000:
            return plural(size, "byte") if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1000
    return f"{value:.1f} TB"


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _print_list(title: str, lines: list[str]) -> None:
    if not lines:
        return
    typer.echo("")
    typer.echo(f"{title} ({len(lines)}):")
    for line in lines:
        typer.echo(f"  {report.printable(line)}")


def _print_scan(result: scanner.ScanResult) -> None:
    typer.echo(
        f"{plural(len(result.files), 'file')} to archive, {format_size(result.total_bytes)}, "
        f"in {result.root}."
    )
    cloud = result.cloud_only
    if cloud:
        typer.echo(
            f"Cloud-only, not on this computer yet: {plural(len(cloud), 'file')}. "
            "Reading them downloads "
            f"{format_size(result.cloud_only_bytes)}."
        )
    _print_list("Ignored", result.ignored)
    _print_list(
        f"Left out by your rules, {format_size(result.ruled_out_bytes)}",
        [f"{item.file.rel_path}: {item.why}" for item in result.ruled_out],
    )
    _print_list("Skipped", [f"{item.rel_path}: {item.reason.value}" for item in result.skipped])
    _print_list("Cloud-only", [f"{item.rel_path} ({format_size(item.size)})" for item in cloud])
    _print_list("Cannot be read", [f"{item.rel_path}: {item.reason}" for item in result.unreadable])


def _print_hashes(hashes: scanner.HashResult) -> None:
    typer.echo("")
    typer.echo(f"{plural(len(hashes.hashed), 'file')} hashed (SHA-256).")
    _print_list(
        "Changed while reading, not hashed: scan again later",
        [item.rel_path for item in hashes.changed],
    )
    _print_list("Cannot be read", [f"{item.rel_path}: {item.reason}" for item in hashes.unreadable])
    groups = hashes.duplicates()
    if groups:
        typer.echo("")
        typer.echo(
            f"Duplicates inside this folder ({plural(len(groups), 'group')} of the same content):"
        )
        for group in groups:
            typer.echo(f"  {format_size(group[0].size)}:")
            for item in group:
                typer.echo(f"    {item.file.rel_path}")


def _leave_out(ignore: list[str], names: tuple[str, ...] | None = None) -> rules.Rules:
    """What the settings leave out, and the patterns of ``--ignore``. Raises ConfigError."""
    return archive_job.saved_rules(names).adding(ignore)


def run_scan(
    folder: Path,
    hash_files: bool,
    ignore: list[str],
    disk_usage: Callable[[Path], int] | None = None,
) -> int:
    """Scan, and hash if asked. Returns the exit code. Kept separate for tests."""
    try:
        result = scanner.scan(folder, _leave_out(ignore))
    except (config.ConfigError, scanner.ScanError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    _print_scan(result)
    if not hash_files:
        return 0
    hashes = _hash_or_report(result, disk_usage)
    if hashes is None:
        return 1
    _print_hashes(hashes)
    return 0


_SLEEP_HINT = "If it goes to sleep before this finishes, run the same command again."


@contextmanager
def _staying_awake(announce: bool = True) -> Iterator[None]:
    """Keep the computer awake for the block. Never stops the work.

    ``announce`` prints the "kept awake" or "not available" line; a failure is always printed.
    """
    with awake.keep_awake() as result:
        if result.state is awake.State.FAILED:
            typer.echo(f"Note: IceDepot could not keep this computer awake: {result.detail}.")
            typer.echo(f"  {_SLEEP_HINT}")
        elif announce and result.state is awake.State.ON:
            typer.echo(
                "Keeping this computer awake until this finishes. The screen can still turn "
                "off, and closing a laptop's lid can still put it to sleep."
            )
        elif announce:
            typer.echo(
                f"Note: IceDepot cannot keep this computer awake on this system. {_SLEEP_HINT}"
            )
        yield


def _hash_or_report(
    result: scanner.ScanResult,
    disk_usage: Callable[[Path], int] | None,
    chunk_hint: bool = False,
) -> scanner.HashResult | None:
    """Hash the files, keeping the computer awake, or print why there is not enough space
    and return None. ``chunk_hint`` adds how to archive the folder in chunks."""
    try:
        with _staying_awake():
            return scanner.hash_files(result, disk_usage=disk_usage)
    except scanner.NotEnoughSpace as error:
        typer.echo("", err=True)
        typer.echo(
            f"Error: not enough free space to read the cloud-only files. They need "
            f"{format_size(error.needed)} free (including 1 GB to spare), and the disk has "
            f"{format_size(error.free)} free. Nothing was read.",
            err=True,
        )
        if chunk_hint:
            typer.echo(
                "To archive this folder a few GB at a time, add --chunked: IceDepot then "
                "waits between chunks while you free space.",
                err=True,
            )
        return None


@app.command("scan")
def scan_command(
    folder: Annotated[Path, typer.Argument(help="The folder to scan.")],
    hash_files: Annotated[
        bool,
        typer.Option(
            "--hash",
            help="Also read every file to compute its SHA-256 and find duplicates. "
            "Downloads cloud-only files.",
        ),
    ] = False,
    ignore: Annotated[
        list[str] | None,
        typer.Option(
            "--ignore",
            help="Also leave out the files with this name, such as '*.bak', besides what the "
            "settings leave out. Can be repeated.",
        ),
    ] = None,
) -> None:
    """List the files IceDepot would archive from a folder. Only reads; no AWS call."""
    code = run_scan(folder, hash_files, ignore or [])
    if code:
        raise typer.Exit(code=code)


def _print_plan(archive_plan: plan.ArchivePlan) -> None:
    upload = plan.Action.UPLOAD
    typer.echo("")
    typer.echo(f"Archive plan for the folder {report.printable(archive_plan.into)} of the archive:")
    if archive_plan.bucket:
        typer.echo(f"  Bucket: {archive_plan.bucket}.")
    else:
        typer.echo(
            "  Bucket: none known yet on this computer, so every file is planned for upload."
        )
    typer.echo(
        f"  To upload: {plural(archive_plan.count(upload), 'file')}, "
        f"{format_size(archive_plan.bytes(upload))}."
    )
    typer.echo(
        f"  Already archived: {plural(archive_plan.count(plan.Action.ALREADY_ARCHIVED), 'file')}."
    )
    for action, label in (
        (plan.Action.DUPLICATE_OF_ARCHIVE, "Duplicates of archived files"),
        (plan.Action.DUPLICATE_IN_BATCH, "Duplicates inside this folder"),
    ):
        typer.echo(
            f"  {label}: {plural(archive_plan.count(action), 'file')}, "
            f"{format_size(archive_plan.bytes(action))}, not uploaded "
            "(recorded as other paths of the same content)."
        )
    _print_list(
        "Renamed so nothing archived is overwritten",
        [f"{entry.rel_path} -> {entry.key}" for entry in archive_plan.renamed],
    )
    _print_list(
        "Not archived, key longer than 1,024 bytes: shorten the path",
        [entry.rel_path for entry in archive_plan.with_action(plan.Action.KEY_TOO_LONG)],
    )


def _hash_and_plan(
    folder: Path,
    name: str,
    leave_out: rules.Rules,
    archive_catalog: catalog.Catalog,
    disk_usage: Callable[[Path], int] | None,
    bucket: str | None,
    names: tuple[str, ...] | None = None,
) -> tuple[scanner.HashResult, plan.ArchivePlan] | None:
    """Scan, hash and plan, printing each step. None when hashing could not start."""
    result = scanner.scan(folder, leave_out, names=names)
    _print_scan(result)
    hashes = _hash_or_report(result, disk_usage, chunk_hint=names is None)
    if hashes is None:
        return None
    _print_hashes(hashes)
    archive_plan = plan.build_plan(hashes, name, archive_catalog, bucket)
    _print_plan(archive_plan)
    return hashes, archive_plan


def _print_estimate(
    archive_plan: plan.ArchivePlan,
    region: str,
    part_size: int = storage.PART_SIZE,
    previews: media.Previews = media.ALL_PREVIEWS,
) -> cost.Estimate | None:
    """Print the cost estimate of the plan's uploads in the bucket's region.

    None when there is nothing to upload or no estimate can be made.
    """
    if not archive_plan.count(plan.Action.UPLOAD):
        return None
    typer.echo("")
    try:
        prices = cost.prices_for(region)
    except cost.PriceError as error:
        typer.echo(f"Cost estimate not available: {error}")
        return None
    if prices is None:
        typer.echo(
            f"Cost estimate not available: IceDepot has no prices for {region}. Expect a higher "
            "bill than in US East (N. Virginia), one of the cheapest regions."
        )
        return None
    estimate = cost.estimate(archive_plan, prices, part_size, previews)
    checks = plural(estimate.check_requests, "check")
    typer.echo(
        f"Cost estimate ({prices.region_name}, {prices.region}; prices checked {prices.checked}):"
    )
    typer.echo(
        f"  Upload, once: {cost.format_money(estimate.upload)} "
        f"({plural(estimate.upload_requests, 'upload request')}, {checks})."
    )
    typer.echo(f"  Storage: {cost.format_money(estimate.per_month)} a month.")
    typer.echo(
        f"  Least storage charge, as Deep Archive bills each file for {prices.minimum_days} "
        f"days: {cost.format_money(estimate.minimum)}."
    )
    if estimate.thumbnails:
        typer.echo(
            f"  Includes {plural(estimate.thumbnails, 'thumbnail')} of photos and videos, "
            "kept in S3 Standard."
        )
    if estimate.previews:
        typer.echo(
            f"  Includes {plural(estimate.previews, 'preview')} ({estimate.preview_kinds}), "
            "kept in S3 Standard. Turn them off with --no-previews or --no-clips."
        )
    return estimate


def _ready_to_upload(overview: OverviewProvider) -> status.Overview | None:
    """Check the sign-in and the bucket. Prints why and returns None when not ready."""
    result = overview()
    connection = result.connection
    if connection.state is not auth.SignIn.READY or connection.bucket is None:
        typer.echo(f"Error: {_SIGN_IN_TEXT.get(connection.state, 'Not ready.')}", err=True)
        if connection.detail:
            typer.echo(connection.detail, err=True)
        if connection.state is auth.SignIn.NOT_SIGNED_IN:
            typer.echo("", err=True)
            _print_steps(setup_guide.sign_in_steps())
        typer.echo("Nothing was read or uploaded.", err=True)
        return None
    if health.has_problem(result.results):
        typer.echo(
            f"Error: the bucket {connection.bucket} has a problem. Fix it before archiving "
            "(see `icedepot status`). Nothing was read or uploaded.",
            err=True,
        )
        for check in result.results:
            if check.status is health.Status.PROBLEM:
                typer.echo(f"  {check.title}: {check.advice}", err=True)
        return None
    return result


def _confirm(
    archive_plan: plan.ArchivePlan, bucket: str, estimate: cost.Estimate | None = None
) -> bool:
    upload = plan.Action.UPLOAD
    typer.echo("")
    cost_text = "Cost estimate not available. "
    if estimate is not None:
        cost_text = (
            f"Estimated cost: {cost.format_money(estimate.upload)} once, then "
            f"{cost.format_money(estimate.per_month)} a month. "
        )
    question = (
        f"Upload {plural(archive_plan.count(upload), 'file')} "
        f"({format_size(archive_plan.bytes(upload))}) to Deep Archive in the bucket {bucket}? "
        f"{cost_text}"
        "Deep Archive bills each file for at least 180 days, even if it is deleted sooner."
    )
    if not archive_plan.count(upload):
        question = "Record the duplicates listed above as other paths of archived files?"
    try:
        return bool(typer.confirm(question, default=False))
    except typer.Abort:
        return False


def _print_progress(total: int) -> Callable[[archive.FileResult], None]:
    done = 0

    def show(result: archive.FileResult) -> None:
        nonlocal done
        done += 1
        line = f"[{done}/{total}] {result.rel_path}: {result.outcome.value}"
        if result.renamed:
            line += f" (stored as {result.key})"
        if result.detail:
            line += f": {result.detail}"
        typer.echo(line)

    return show


def _left_out(hashes: scanner.HashResult, archive_plan: plan.ArchivePlan) -> list[str]:
    """Files the plan could not include: not hashed, or with a key too long."""
    return (
        [f"{item.rel_path}: changed while hashing" for item in hashes.changed]
        + [f"{item.rel_path}: {item.reason}" for item in hashes.unreadable]
        + [
            f"{entry.rel_path}: key longer than 1,024 bytes"
            for entry in archive_plan.with_action(plan.Action.KEY_TOO_LONG)
        ]
    )


LIMITATIONS_HINT = (
    "Those files are archived safely; only their preview is missing. On Windows and Linux, "
    "HEIC photos get no thumbnail, and videos get one once ffmpeg is installed: see "
    "Limitations in the README."
)


def _print_recovered(recovered: archive.Recovered) -> None:
    """Say what was done about runs that an earlier session left unfinished."""
    for line in archive.recovered_lines(recovered):
        typer.echo("")
        typer.echo(line)


def _print_summary(
    result: archive.ArchiveResult, archive_plan: plan.ArchivePlan, hashes: scanner.HashResult
) -> int:
    _print_recovered(result.recovered)
    typer.echo("")
    typer.echo(
        f"Archived and verified: {plural(len(result.archived), 'file')}, "
        f"{format_size(result.archived_bytes)}."
    )
    aliases = result.with_outcome(archive.Outcome.ALIAS)
    typer.echo(f"Recorded as other paths of archived files: {plural(len(aliases), 'file')}.")
    typer.echo(
        f"Already archived: {plural(archive_plan.count(plan.Action.ALREADY_ARCHIVED), 'file')}."
    )
    typer.echo(f"Thumbnails made: {result.thumbnails_made}.")
    _print_list(
        "Archived without a thumbnail",
        [f"{item.rel_path}: {item.thumbnail_problem}" for item in result.without_thumbnail],
    )
    if any(item.thumbnail_problem in media.LIMITATIONS for item in result.without_thumbnail):
        typer.echo(LIMITATIONS_HINT)
    typer.echo(f"Previews made: {result.previews_made}.")
    _print_list(
        "Archived without a preview",
        [f"{item.rel_path}: {item.preview_problem}" for item in result.without_preview],
    )
    _print_list(
        "Renamed so nothing archived is overwritten",
        [f"{item.rel_path} -> {item.key}" for item in result.renamed],
    )
    not_archived = [
        f"{item.rel_path}: {item.outcome.value}, {item.detail}" for item in result.failures
    ] + _left_out(hashes, archive_plan)
    _print_list("Not archived, left in place: archive again later", not_archived)
    if result.manifest_key:
        typer.echo("")
        typer.echo(f"Manifest written: {result.manifest_key}.")
    if result.manifest_error:
        typer.echo("")
        typer.echo(f"The batch manifest was not written: {result.manifest_error}.")
    if result.interrupted:
        typer.echo("")
        typer.echo(
            "Stopped before the end. Run the same command again to carry on: files already "
            "verified are kept and not uploaded again."
        )
    if result.interrupted:
        return 130
    return 0 if result.manifest_error is None and not not_archived else 1


_LOCAL_FILES_UNCHANGED = "Your local files were not changed: IceDepot only read them."


def _print_report(result: report.Report) -> None:
    typer.echo("")
    _print_safe(result, "Safe to delete (archived, verified and unchanged)")
    _print_list(
        "Not safe to delete: keep these",
        [f"{item.rel_path}: {item.text}" for item in result.not_safe],
    )
    typer.echo("")
    typer.echo(
        "IceDepot did not delete anything and never will. Remove the files listed as safe "
        "yourself, outside IceDepot, when you are ready."
    )


def _print_safe(result: report.Report, title: str) -> None:
    """The safe files of a report: their count, then the safe folders and loose files."""
    typer.echo(f"{title}: {plural(len(result.safe), 'file')}, {format_size(result.safe_bytes)}.")
    if result.whole_folder:
        typer.echo(f"The whole folder {result.root} is safe to delete.")
    else:
        _print_list(
            f"Folders safe to delete, in {result.root}",
            [f"{folder}/" for folder in result.safe_folders],
        )
        _print_list(
            "Files safe to delete, outside those folders",
            [f"{item.rel_path}" for item in result.loose_files],
        )


def _note_path_ok(note: Path | None, folder: Path) -> bool:
    """Check the note path before any work, so a long archive does not end in a refusal."""
    if note is None:
        return True
    try:
        report.check_note_path(note, folder)
    except report.NoteError as error:
        typer.echo(f"Error: {error} Nothing was read.", err=True)
        return False
    return True


def _write_note(result: report.Report, note: Path, old_catalog: str = "") -> bool:
    """Write the note, printing the outcome. False when it was not written."""
    typer.echo("")
    try:
        text = report.note_text(result, version("icedepot"), old_catalog=old_catalog)
        report.write_note(text, note, result.root)
    except report.NoteError as error:
        typer.echo(f"Error: the note was not written. {error}", err=True)
        return False
    typer.echo(f"Note written: {note} ({plural(len(result.safe), 'file')} listed).")
    return True


def _report(
    folder: Path,
    name: str,
    leave_out: rules.Rules,
    note: Path | None,
    hashes: scanner.HashResult,
    bucket: str,
    names: tuple[str, ...] | None = None,
) -> bool:
    """List the folder again (only the files ``names`` when given), print the safe-to-delete
    report and write the note if asked.

    Files confirmed by this run's hashes have their modified time recorded, so a later
    `icedepot report` finds them safe too. Returns False when the report could not be made,
    or the note was asked for and not written.
    """
    hashed = {item.file.rel_path: item for item in hashes.hashed}
    try:
        listing = scanner.scan(folder, leave_out, names=names)
        with catalog.open_catalog() as archive_catalog:
            result = report.build(listing, name, archive_catalog, bucket, hashed=hashed)
            report.record_confirmations(result, archive_catalog)
    except (catalog.CatalogError, scanner.ScanError) as error:
        typer.echo("")
        typer.echo(
            f"Error: the safe-to-delete report could not be made: {error} "
            "Run `icedepot report` on the folder later.",
            err=True,
        )
        return False
    _print_report(result)
    return note is None or _write_note(result, note)


def _print_saved(saved: snapshot.Saved) -> None:
    if saved.unchanged:
        typer.echo(f"Catalog snapshot: the newest one, {saved.key}, is up to date.")
    else:
        typer.echo(f"Catalog snapshot saved: {saved.key}.")
    if saved.removed:
        typer.echo(
            f"Older snapshots removed (the newest {snapshot.KEEP} are kept): {len(saved.removed)}."
        )
    if saved.removal_error:
        typer.echo(f"Older snapshots not all removed: {saved.removal_error}.", err=True)


def _settle(s3: object, bucket: str, held: marker.Held) -> sync.Settled:
    """Save the snapshot under the lock, merging first when another computer saved one, and
    print the merge. Raises SyncError (LockLost when the lock is no longer this run's)."""
    settled = sync.save_under_lock(s3, bucket, held)
    if settled.merged is not None:
        for line in sync.merge_lines(settled.merged):
            typer.echo(report.printable(line))
    return settled


def _save_snapshot(s3: object, bucket: str, held: marker.Held) -> snapshot.Saved | None:
    """Save a catalog snapshot after a run that wrote to the catalog. Never raises. A report on
    what is safe to delete comes after it: saving takes in what another computer deleted."""
    typer.echo("")
    try:
        saved = _settle(s3, bucket, held).saved
    except sync.LockLost as error:
        typer.echo(f"Warning: {error}. {sync.staleness_line(bucket)}", err=True)
        return None
    except sync.SyncError as error:
        typer.echo(
            f"Catalog snapshot not saved: {report.printable(sync.snapshot_problem(error))}. "
            f"Run `icedepot snapshot` to save one. {sync.staleness_line(bucket)}",
            err=True,
        )
        return None
    _print_saved(saved)
    return saved


def _print_lost_lock() -> int:
    """Say that this run lost its lock. Returns the exit code."""
    typer.echo(marker.LOST_LOCK, err=True)
    return 1


def _marker_error(error: marker.MarkerError) -> str:
    text = f"Error: {error}."
    if isinstance(error, marker.LockBusy) and error.lock is not None:
        text += (
            f" If IceDepot is not running on {error.lock.device}, run `icedepot unlock` "
            "to remove the lock."
        )
    return text


def _check_marker(s3: object, bucket: str) -> bool:
    """A read-only look at icedepot.json before any work. False (and says why) when busy."""
    try:
        marker.check(s3, bucket)
    except marker.MarkerError as error:
        typer.echo(f"{_marker_error(error)} Nothing was read or uploaded.", err=True)
        return False
    return True


def _take_lock(s3: object, bucket: str, nothing_done: str) -> marker.Held | None:
    """Take the archive lock. Prints why and returns None when it cannot be taken."""
    try:
        held = marker.acquire(s3, bucket)
    except marker.MarkerError as error:
        typer.echo(f"{_marker_error(error)} {nothing_done}", err=True)
        return None
    if held.took_over is not None:
        typer.echo(
            f"Took over the archive lock left by {held.took_over.device}: it expired at "
            f"{marker.local_time(held.took_over.expires)}."
        )
    return held


def _ensure_readme(s3: object, bucket: str, region: str) -> None:
    """Write README.txt to the bucket when needed. Never raises: a failure is a warning."""
    try:
        outcome = readme.ensure(s3, bucket, region)
    except readme.ReadmeError as error:
        typer.echo(
            f"Bucket README not written: {error}. It is tried again on the next archive.",
            err=True,
        )
        return
    if outcome is readme.Outcome.WRITTEN:
        typer.echo(
            f"Bucket README written: {bucket_files.README_KEY} explains how to get the files "
            "back without IceDepot."
        )
    elif outcome is readme.Outcome.UPDATED:
        typer.echo(f"Bucket README updated: {bucket_files.README_KEY} has the current text.")
    elif outcome is readme.Outcome.KEPT:
        typer.echo(
            f"Bucket README: {bucket_files.README_KEY} was not written by IceDepot, "
            "so it was left as it is."
        )


def _release(held: marker.Held, saved: snapshot.Saved | None, bucket: str) -> None:
    """Give the archive lock back, with the new catalog generation, and note the snapshot as
    this computer's catalog for the next sync. Never raises."""
    if held.renew_error:
        typer.echo(f"The archive lock could not always be renewed: {held.renew_error}.", err=True)
    try:
        released = held.release(sync.catalog_info(held, saved))
        if released:
            sync.note_released(bucket, held, saved)
    except marker.MarkerError as error:
        typer.echo(
            f"Archive lock not released: {error}. It clears by itself within "
            f"{int(marker.LOCK_DURATION.total_seconds() // 60)} minutes, "
            "or run `icedepot unlock`.",
            err=True,
        )
        return
    if not released:
        typer.echo(
            "The archive lock was taken over or removed while this run worked "
            "(it could not be renewed in time). It was left as it is.",
            err=True,
        )


def _signed_in(overview: OverviewProvider) -> status.Overview | None:
    """Check the sign-in only (the bucket is read, not archived to). None when not ready."""
    result = overview()
    connection = result.connection
    if connection.state is not auth.SignIn.READY or connection.bucket is None:
        typer.echo(f"Error: {_SIGN_IN_TEXT.get(connection.state, 'Not ready.')}", err=True)
        if connection.detail:
            typer.echo(connection.detail, err=True)
        if connection.state is auth.SignIn.NOT_SIGNED_IN:
            typer.echo("", err=True)
            _print_steps(setup_guide.sign_in_steps())
        typer.echo("Nothing was changed.", err=True)
        return None
    return result


def run_snapshot(overview: OverviewProvider = status.overview) -> int:
    """Save a catalog snapshot now. Returns the exit code."""
    ready = _signed_in(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    s3 = ready.connection.client("s3")
    held = _take_lock(s3, bucket, "No snapshot was saved.")
    if held is None:
        return 1
    saved: snapshot.Saved | None = None
    try:
        with held.keep_alive():
            try:
                saved = _settle(s3, bucket, held).saved
            except sync.LockLost as error:
                typer.echo(f"Error: {error}.", err=True)
                return 1
            except sync.SyncError as error:
                typer.echo(
                    "Error: the catalog snapshot was not saved: "
                    f"{report.printable(sync.snapshot_problem(error))}.",
                    err=True,
                )
                return 1
    finally:
        _release(held, saved, bucket)
    _print_saved(saved)
    return 0


def run_unlock(yes: bool, overview: OverviewProvider = status.overview) -> int:
    """Remove the archive lock in icedepot.json after asking. Returns the exit code."""
    ready = _signed_in(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    s3 = ready.connection.client("s3")
    try:
        found = marker.load(s3, bucket)
    except marker.Unreadable as error:
        typer.echo(f"{bucket_files.MARKER_KEY} in the bucket cannot be read ({error.reason}).")
        question = (
            f"Replace it with a new {bucket_files.MARKER_KEY}? The next catalog snapshot "
            "fills in the catalog generation again."
        )
        if not yes and not _ask(question):
            typer.echo("Nothing was changed.")
            return 1
        try:
            marker.replace_unreadable(s3, bucket, error.etag)
        except marker.MarkerError as write_error:
            typer.echo(f"Error: {write_error}. Nothing was changed.", err=True)
            return 1
        typer.echo(f"{bucket_files.MARKER_KEY} replaced with a new one, without a lock.")
        return 0
    except marker.MarkerError as error:
        typer.echo(f"Error: {error}. Nothing was changed.", err=True)
        return 1
    lock = found.marker.lock
    if lock is None:
        typer.echo("The archive is not locked: nothing to remove.")
        return 0
    state = (
        "it has expired"
        if lock.expired(datetime.now(UTC))
        else f"it expires at {marker.local_time(lock.expires)} unless renewed"
    )
    since = marker.local_time(lock.since)
    typer.echo(f"The archive is locked by {lock.device} since {since} ({state}).")
    question = (
        f"Remove the archive lock held by {lock.device}? "
        "Only do this if IceDepot is not running there."
    )
    if not yes and not _ask(question):
        typer.echo("Nothing was changed.")
        return 1
    try:
        removed = marker.remove_lock(s3, bucket, lock.id, lock.expires)
    except marker.MarkerError as error:
        typer.echo(f"Error: {error}. Nothing was changed.", err=True)
        return 1
    typer.echo("Archive lock removed." if removed else "The archive is not locked any more.")
    return 0


def _print_sync(result: sync.SyncResult) -> None:
    typer.echo(result.summary())
    if result.kept is not None:
        typer.echo(f"The previous local catalog is kept as {result.kept}.")
    if result.snapshot and result.action in (sync.Action.UPLOADED, sync.Action.MERGED):
        typer.echo(f"Catalog snapshot saved: {result.snapshot}.")
    if result.action is sync.Action.BUSY and result.lock is not None:
        typer.echo(
            f"The archive lock is held by {result.lock.device} since "
            f"{marker.local_time(result.lock.since)}. "
            "Run `icedepot sync` again later.",
            err=True,
        )
    _print_list("Recorded as archived but no longer in the bucket, marked missing", result.missing)
    for line in result.warnings:  # they can name keys and paths from the bucket
        typer.echo(f"Warning: {report.printable(line)}.", err=True)


def _sync_before_archive(s3: object, bucket: str) -> None:
    """Sync the catalog before planning an archive. Never raises: a failure is a warning."""
    try:
        result = sync.sync(s3, bucket)
    except sync.SyncError as error:
        typer.echo(
            f"Warning: the catalog was not synced with the bucket: {report.printable(str(error))}. "
            "The archive goes on with this computer's catalog.",
            err=True,
        )
        return
    _print_sync(result)
    typer.echo("")


def run_sync(overview: OverviewProvider = status.overview) -> int:
    """Sync the local catalog with the bucket's. Returns the exit code."""
    ready = _signed_in(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    typer.echo(f"Syncing the catalog with the bucket {bucket}.")
    try:
        result = sync.sync(ready.connection.client("s3"), bucket)
    except sync.SyncError as error:
        typer.echo(f"Error: {report.printable(str(error))}.", err=True)
        return 1
    _print_sync(result)
    return 1 if result.action is sync.Action.BUSY else 0


def _ask(question: str) -> bool:
    try:
        return bool(typer.confirm(question, default=False))
    except typer.Abort:
        return False


def _print_rebuild(result: rebuild.RebuildResult, bucket: str) -> None:
    if result.base:
        typer.echo(f"Started from the catalog snapshot {result.base}.")
    else:
        typer.echo(f"Started from an empty catalog (no snapshot used), bucket {bucket}.")
    typer.echo(f"Manifests read: {result.manifests_read}.")
    typer.echo(f"Objects added from manifests: {result.objects_from_manifests}.")
    typer.echo(f"Other paths (aliases) added: {result.aliases}.")
    if result.paths_removed:
        typer.echo(f"Other paths left out, removed earlier: {result.paths_removed}.")
    typer.echo(f"Objects recovered from their metadata: {result.recovered}.")
    typer.echo(f"Thumbnails matched by content: {result.thumbnails_matched}.")
    if result.moved:
        typer.echo(f"Files shown where you moved them: {result.moved}.")
    typer.echo(f"Objects in the rebuilt catalog: {result.catalog.object_count(bucket)}.")
    _print_list("Snapshots that could not be used", result.unusable_snapshots)
    _print_list("Could not be read, skipped", result.problems)
    _print_list(
        "In data/ without IceDepot metadata, not recorded",
        result.unrecoverable,
    )
    _print_list(
        "Recorded as archived but no longer in the bucket, marked missing",
        result.missing,
    )


def _replace_catalog(rebuilt: catalog.Catalog, bucket: str, yes: bool) -> bool:
    """Write the rebuilt records of ``bucket`` into the local catalog, keeping a copy of the
    old content. Records of other buckets stay as they are.

    Returns False when the user said no.
    """
    with catalog.open_catalog() as local:
        count = local.object_count()
        if count or local.batch_count():
            moment = datetime.now(UTC)
            name = f"catalog-before-rebuild-{moment:%Y%m%dT%H%M%SZ}.sqlite"
            keep = catalog.catalog_path().parent / name
            if not yes:
                question = (
                    f"Replace the local catalog's records of {bucket} "
                    f"({plural(local.object_count(bucket), 'object')}) with the rebuilt ones "
                    f"({plural(rebuilt.object_count(bucket), 'object')})? Records of other "
                    f"buckets are kept. The current catalog is kept as {keep}."
                )
                try:
                    if not typer.confirm(question, default=False):
                        return False
                except typer.Abort:
                    return False
            local.copy_to(keep)
            typer.echo(f"The previous catalog is kept as {keep}.")
        dropped = local.replace_bucket(rebuilt, bucket)
        typer.echo(f"Catalog rebuilt: {catalog.catalog_path()}.")
    for line in sync.dropped_warnings(dropped):
        typer.echo(f"Warning: {report.printable(line)}", err=True)
    return True


def run_rebuild(
    from_manifests: bool,
    snapshot_key: str | None,
    yes: bool,
    overview: OverviewProvider = status.overview,
) -> int:
    """Rebuild the local catalog from the bucket. Returns the exit code."""
    if from_manifests and snapshot_key is not None:
        typer.echo("Error: use --from-manifests or --snapshot, not both.", err=True)
        return 1
    ready = _signed_in(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    typer.echo(f"Reading the bucket {bucket}. Nothing in it is changed.")
    try:
        with _staying_awake():
            result = rebuild.rebuild(
                ready.connection.client("s3"),
                bucket,
                use_snapshots=not from_manifests,
                snapshot_key=snapshot_key,
            )
    except rebuild.RebuildError as error:
        typer.echo(f"Error: {error} The local catalog was not changed.", err=True)
        return 1
    with result.catalog:
        _print_rebuild(result, bucket)
        typer.echo("")
        try:
            if not _replace_catalog(result.catalog, bucket, yes):
                typer.echo("The local catalog was not changed.")
                return 1
        except catalog.CatalogError as error:
            typer.echo(f"Error: {error}", err=True)
            return 1
    return 0 if result.clean else 1


def _into(folder: Path, given: str | None) -> str:
    """The folder of the archive for the files of ``folder``: the one ``given``, else the one they
    went to last, else the folder's own name. Raises PlanError and CatalogError."""
    if given is not None:
        return destination.exact(folder, given)
    with catalog.open_read_only() as archive_catalog:
        before = destination.last_place(archive_catalog, archive_catalog.last_bucket(), folder)
    if before is None:
        return destination.own_name(folder)
    if before != Path(os.path.abspath(folder)).name:
        typer.echo(
            f"This folder went to {report.printable(before)} in the archive before, so that one "
            "is used. Choose another with --folder."
        )
    return before


def _asked_into(
    folder: Path, typed: str | None, keep_name: bool, collection: str | None
) -> str | None:
    """The folder of the archive the options ask for, None when they ask for none. Raises
    typer.Exit."""
    problem = ""
    if collection is not None:
        if typed is None and keep_name:
            return collection
        problem = "--collection is the older name of --folder: use --folder only."
    elif typed is None and keep_name:
        return None
    try:
        if not problem:
            return destination.whole(typed or "", folder, keep_name=keep_name)
    except destination.PlanError as error:
        problem = str(error)
    typer.echo(f"Error: {problem}", err=True)
    raise typer.Exit(code=1)


_FOLDER_HELP = (
    "The folder in the archive, such as photo/mobile. The name of the folder you archive is "
    "added at its end. Default: where it went last time, or a folder of its own name."
)
_KEEP_NAME_HELP = "Whether --folder gets the name of the folder you archive at its end."
IntoOption = Annotated[str | None, typer.Option("--folder", metavar="PATH", help=_FOLDER_HELP)]
KeepNameOption = Annotated[bool, typer.Option("--keep-name/--no-keep-name", help=_KEEP_NAME_HELP)]
# Means what it did when the archive had one level of names: the whole folder, nothing added.
CollectionOption = Annotated[str | None, typer.Option("--collection", hidden=True)]


def run_report(
    folder: Path,
    into: str | None,
    ignore: list[str],
    note: Path | None = None,
    *,
    offline: bool = False,
    overview: OverviewProvider = status.overview,
) -> int:
    """Print the safe-to-delete report, after syncing the catalog when signed in (unless
    ``offline``). Returns the exit code."""
    if not _note_path_ok(note, folder):
        return 1
    try:
        name = _into(folder, into)
        listing = scanner.scan(folder, _leave_out(ignore))
    except (plan.PlanError, config.ConfigError, scanner.ScanError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    old_catalog = _sync_before_report(offline, overview)
    try:
        with catalog.open_read_only() as archive_catalog:
            bucket = archive_catalog.last_bucket()
            result = report.build(listing, name, archive_catalog, bucket)
    except (plan.PlanError, catalog.CatalogError, scanner.ScanError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    checked = len(listing.files) + len(listing.ruled_out)
    typer.echo(f"Checked {plural(checked, 'file')} in {listing.root} against the catalog.")
    if bucket:
        typer.echo(f"Bucket checked: {bucket}, the last bucket archived to on this computer.")
    else:
        typer.echo("No bucket known yet on this computer: nothing was archived from it.")
    _print_report(result)
    written = note is None or _write_note(result, note, old_catalog)
    typer.echo("")
    typer.echo(_LOCAL_FILES_UNCHANGED)
    return 0 if written else 1


def _sync_before_report(offline: bool, overview: OverviewProvider) -> str:
    """Sync the catalog before the report when signed in (specs/command-line). Never raises:
    when there is no sync, say how old the catalog is, and return that line."""
    try:
        with catalog.open_read_only() as archive_catalog:
            bucket = archive_catalog.last_bucket()
    except catalog.CatalogError:
        bucket = None
    if offline:
        return _print_stale("With --offline, the catalog was not synced.", bucket)
    connection = overview().connection
    if connection.state is not auth.SignIn.READY or connection.bucket is None:
        reason = _SIGN_IN_TEXT.get(connection.state, "Not signed in.")
        return _print_stale(f"The catalog was not synced with the bucket. {reason}", bucket)
    if bucket is not None and bucket != connection.bucket:
        return _print_stale(
            f"The catalog was not synced: you are signed in to {connection.bucket}, and the "
            f"report checks {bucket}.",
            bucket,
        )
    bucket = connection.bucket
    try:
        result = sync.sync(connection.client("s3"), bucket)
    except sync.SyncError as error:
        return _print_stale(f"The catalog was not synced: {error}.", bucket)
    _print_sync(result)
    if result.action is sync.Action.BUSY:
        return _print_stale("The catalog was not brought up to date.", bucket)
    typer.echo("")
    return ""


def _print_stale(reason: str, bucket: str | None) -> str:
    line = sync.staleness_line(bucket)
    typer.echo(f"Warning: {report.printable(reason)} {line}", err=True)
    typer.echo("")
    return line


def _finish_unfinished(s3: object, bucket: str, folder: Path, into: str) -> None:
    """Finish the batches an earlier run left unfinished, at an archive run of ``folder``.
    Never raises."""
    try:
        with catalog.open_catalog() as archive_catalog:
            source = os.path.abspath(folder)
            recovered = archive.go_on(s3, bucket, archive_catalog, source, into)
    except catalog.CatalogError as error:
        typer.echo(f"Earlier unfinished runs were not checked: {error}")
        return
    _print_recovered(recovered)


def _save_under_lock(s3: object, bucket: str, region: str, folder: Path, into: str) -> None:
    """Take the lock, make sure of the README, save a snapshot, release. Never raises."""
    typer.echo("")
    held = _take_lock(s3, bucket, "No catalog snapshot was saved; run `icedepot snapshot` later.")
    if held is None:
        typer.echo(sync.staleness_line(bucket), err=True)
        return
    saved: snapshot.Saved | None = None
    try:
        with held.keep_alive():
            _ensure_readme(s3, bucket, region)
            _finish_unfinished(s3, bucket, folder, into)
            saved = _save_snapshot(s3, bucket, held)
    finally:
        _release(held, saved, bucket)


def _pause_on_enter(pacer: pacing.Pacer, lines: TextIO, finished: threading.Event) -> None:
    """Each line typed (Enter) pauses or resumes the uploads, until the run is finished."""
    for _ in lines:
        if finished.is_set():
            return
        if pacer.paused:
            pacer.resume()
            typer.echo("Carrying on.")
        else:
            pacer.pause()
            typer.echo(
                "Paused after the current file or part. Press Enter to carry on, Ctrl+C to stop."
            )


def _start_pause_keys(pacer: pacing.Pacer, lines: TextIO | None) -> threading.Event:
    """Listen for Enter in a terminal. Returns the event that ends the listening."""
    finished = threading.Event()
    if lines is None and sys.stdin is not None and sys.stdin.isatty():
        lines = sys.stdin
    if lines is not None:
        typer.echo("Press Enter to pause the uploads and Enter again to carry on.")
        threading.Thread(target=_pause_on_enter, args=(pacer, lines, finished), daemon=True).start()
    return finished


def _print_chunks(parts: chunks.Split, size: int) -> None:
    typer.echo("")
    typer.echo(
        f"Chunked mode: {plural(parts.files, 'file')} to read, "
        f"{format_size(parts.total_bytes)}, in {plural(len(parts.chunks), 'chunk')} of at most "
        f"{format_size(size)} to download each ({format_size(parts.cloud_only_bytes)} to "
        "download in all)."
    )
    if parts.known:
        typer.echo(
            "Already archived, not read again (same size and modified time as recorded): "
            f"{plural(len(parts.known), 'file')}, {format_size(parts.known_bytes)}."
        )
    for chunk in parts.chunks:
        typer.echo(
            f"  Chunk {chunk.number}: {plural(len(chunk.files), 'file')}, "
            f"{format_size(chunk.total_bytes)}, {format_size(chunk.cloud_only_bytes)} to download."
        )


def _print_upper_estimate(
    parts: chunks.Split,
    name: str,
    bucket: str | None,
    region: str,
    part_size: int,
    previews: media.Previews,
) -> cost.Estimate | None:
    """The cost if every file still to read were uploaded: duplicates are found later."""
    files = [item for chunk in parts.chunks for item in chunk.files]
    if not files:
        return None
    typer.echo("")
    typer.echo(
        "The cost below counts every file still to read as uploaded. Files already archived "
        "and duplicates are found as each chunk is read, so the real cost can only be lower."
    )
    return _print_estimate(chunks.unread_plan(files, name, bucket), region, part_size, previews)


def _confirm_chunked(parts: chunks.Split, bucket: str, estimate: cost.Estimate | None) -> bool:
    typer.echo("")
    cost_text = "Cost estimate not available. "
    if estimate is not None:
        cost_text = (
            f"Estimated cost, at most: {cost.format_money(estimate.upload)} once, then "
            f"{cost.format_money(estimate.per_month)} a month. "
        )
    question = (
        f"Archive up to {plural(parts.files, 'file')} ({format_size(parts.total_bytes)}) to "
        f"Deep Archive in the bucket {bucket}, one chunk at a time "
        f"({plural(len(parts.chunks), 'chunk')})? {cost_text}"
        "Deep Archive bills each file for at least 180 days, even if it is deleted sooner."
    )
    try:
        return bool(typer.confirm(question, default=False))
    except typer.Abort:
        return False


def _safe_so_far(
    folder: Path, name: str, leave_out: rules.Rules, done: list[chunks.ChunkDone], bucket: str
) -> report.Report | None:
    """The safe-to-delete report of the whole folder now, or None when it cannot be made."""
    hashed = {item.file.rel_path: item for part in done for item in part.hashes.hashed}
    try:
        listing = scanner.scan(folder, leave_out)
        with catalog.open_read_only() as archive_catalog:
            return report.build(listing, name, archive_catalog, bucket, hashed=hashed)
    except (catalog.CatalogError, scanner.ScanError):
        return None


def _print_chunked_totals(run: chunks.ChunkedRun) -> None:
    typer.echo("")
    typer.echo(
        f"Chunks done: {len(run.done)} of {len(run.chunks)}. Archived and verified in all: "
        f"{plural(len(run.archived), 'file')}, {format_size(run.archived_bytes)}. "
        f"Not archived: {plural(len(run.failures), 'file')}."
    )
    left = run.not_started
    if left:
        files = sum(len(chunk.files) for chunk in left)
        typer.echo(
            f"Not read yet, because the run stopped first: {plural(files, 'file')} in "
            f"{plural(len(left), 'chunk')}. Run the same command again to carry on: files "
            "already archived are not read again."
        )


def _run_chunked(
    folder: Path,
    dry_run: bool,
    name: str,
    leave_out: rules.Rules,
    size: int,
    disk_usage: Callable[[Path], int] | None,
    yes: bool,
    overview: OverviewProvider,
    part_size: int,
    note: Path | None,
    previews: media.Previews,
    speed_limit: float | None,
    pause_keys: TextIO | None,
    sleep: Callable[[float], None],
) -> int:
    """``icedepot archive --chunked``: archive the folder one chunk at a time."""
    if dry_run:
        listing = scanner.scan(folder, leave_out)
        _print_scan(listing)
        with catalog.open_read_only() as archive_catalog:
            expected = archive_job.local_bucket(archive_catalog.last_bucket())
            parts = chunks.split(
                listing.files,
                size,
                into=name,
                archive_catalog=archive_catalog,
                bucket=expected,
            )
        _print_chunks(parts, size)
        _print_upper_estimate(
            parts, name, expected, archive_job.local_region(), part_size, previews
        )
        typer.echo("")
        typer.echo("Dry run: no file was read, nothing was uploaded and nothing was changed.")
        return 0
    ready = _ready_to_upload(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    region = ready.connection.region
    s3 = ready.connection.client("s3")
    if not _check_marker(s3, bucket):
        return 1
    _sync_before_archive(s3, bucket)
    listing = scanner.scan(folder, leave_out)
    _print_scan(listing)
    with catalog.open_read_only() as archive_catalog:
        parts = chunks.split(
            listing.files, size, into=name, archive_catalog=archive_catalog, bucket=bucket
        )
    _print_chunks(parts, size)
    if not parts.chunks:
        typer.echo("")
        typer.echo("Nothing to read: every file is already archived or listed above.")
        _save_under_lock(s3, bucket, region, folder, name)
        written = _report(folder, name, leave_out, note, scanner.HashResult(), bucket)
        typer.echo("")
        typer.echo(_LOCAL_FILES_UNCHANGED)
        return 0 if written else 1
    estimate = _print_upper_estimate(parts, name, bucket, region, part_size, previews)
    if not yes and not _confirm_chunked(parts, bucket, estimate):
        typer.echo("Nothing was read or uploaded, and nothing was changed.")
        return 1
    typer.echo("")
    held = _take_lock(s3, bucket, "Nothing was uploaded.")
    if held is None:
        return 1
    total = len(parts.chunks)
    done: list[chunks.ChunkDone] = []
    codes: list[int] = []
    shown: dict[str, Callable[[archive.FileResult], None]] = {}
    saved: snapshot.Saved | None = None
    pacer = pacing.Pacer(speed_limit)
    if speed_limit is not None:
        typer.echo(f"Upload speed limited to {pacing.format_mbit(speed_limit)}.")

    def waiting(chunk: chunks.Chunk, needed: int, free: int) -> None:
        nonlocal saved
        if not done:  # after a chunk it was saved already
            saved = _save_snapshot(s3, bucket, held) or saved
        typer.echo("")
        typer.echo(
            f"Waiting for free space: chunk {chunk.number} of {total} needs "
            f"{format_size(needed)} free to download its cloud-only files (including 1 GB to "
            f"spare), and the disk has {format_size(free)} free."
        )
        found = _safe_so_far(folder, name, leave_out, done, bucket)
        if found is not None and found.safe:
            _print_safe(found, "Safe to delete so far")
        typer.echo(
            "To free space, delete files listed as safe to delete (then empty the Trash or "
            "bin), or make files online-only again in iCloud Drive or Google Drive (in "
            "Finder: Remove Download). IceDepot never removes files itself."
        )
        typer.echo(
            f"IceDepot checks the free space every {chunks.POLL_SECONDS:g} seconds and carries "
            "on by itself. Ctrl+C stops; running the same command again carries on."
        )

    def planned(
        chunk: chunks.Chunk, hashes: scanner.HashResult, chunk_plan: plan.ArchivePlan
    ) -> None:
        upload = plan.Action.UPLOAD
        typer.echo("")
        typer.echo(
            f"Chunk {chunk.number} of {total}: {plural(len(hashes.hashed), 'file')} read and "
            f"hashed, {plural(chunk_plan.count(upload), 'file')} to upload "
            f"({format_size(chunk_plan.bytes(upload))})."
        )
        todo = sum(
            1
            for entry in chunk_plan.entries
            if entry.action not in (plan.Action.ALREADY_ARCHIVED, plan.Action.KEY_TOO_LONG)
        )
        shown["progress"] = _print_progress(todo)

    def progress(result: archive.FileResult) -> None:
        shown["progress"](result)

    def chunk_done(part: chunks.ChunkDone) -> None:
        nonlocal saved
        done.append(part)
        codes.append(_print_summary(part.result, part.plan, part.hashes))
        if part.result.interrupted or part.chunk.number == total:
            return
        # First: it takes in what another computer deleted meanwhile.
        saved = _save_snapshot(s3, bucket, held) or saved
        found = _safe_so_far(folder, name, leave_out, done, bucket)
        if found is not None:
            typer.echo("")
            typer.echo(
                f"Safe to delete so far: {plural(len(found.safe), 'file')}, "
                f"{format_size(found.safe_bytes)}."
            )

    listening = _start_pause_keys(pacer, pause_keys)
    try:
        with _staying_awake(announce=False), held.keep_alive():
            _ensure_readme(s3, bucket, region)
            run = chunks.carry_out_in_chunks(
                parts.chunks,
                root=listing.root,
                into=name,
                s3=s3,
                bucket=bucket,
                source=Path(os.path.abspath(folder)),
                disk_usage=disk_usage,
                sleep=sleep,
                waiting=waiting,
                planned=planned,
                progress=progress,
                chunk_done=chunk_done,
                part_size=part_size,
                previews=previews,
                pacer=pacer,
                stop=lambda: held.lost,
            )
            listening.set()
            _print_chunked_totals(run)
            saved = _save_snapshot(s3, bucket, held) or saved
            written = _report(folder, name, leave_out, note, run.hashes, bucket)
    finally:
        listening.set()
        _release(held, saved, bucket)
    typer.echo("")
    typer.echo(_LOCAL_FILES_UNCHANGED)
    if run.interrupted:
        return _print_lost_lock() if held.lost else 130
    return max(codes, default=0) or (0 if written else 1)


def run_archive(
    folder: Path,
    dry_run: bool,
    into: str | None,
    ignore: list[str],
    disk_usage: Callable[[Path], int] | None = None,
    yes: bool = False,
    overview: OverviewProvider = status.overview,
    part_size: int = storage.PART_SIZE,
    note: Path | None = None,
    previews: media.Previews = media.ALL_PREVIEWS,
    speed_limit: float | None = None,
    pause_keys: TextIO | None = None,
    chunk_gb: float | None = None,
    sleep: Callable[[float], None] = time.sleep,
    names: tuple[str, ...] | None = None,
    use_settings_rules: bool = True,
) -> int:
    """Plan an archive of the folder, and carry it out unless ``dry_run``.

    ``names`` archives only those files directly inside the folder. Without
    ``use_settings_rules``, only ``ignore`` leaves files out, not the settings.

    ``speed_limit`` is in Mbit/s. ``pause_keys`` are the lines that pause and resume the
    uploads; by default the terminal's, when there is one. ``chunk_gb`` turns on chunked
    mode, with chunks of that many GB to download; ``sleep`` is how chunked mode waits
    between checks of the free space. Returns the exit code. Kept separate for tests.
    """
    if dry_run and note is not None:
        typer.echo(
            "Error: --note cannot be used with --dry-run: a dry run archives nothing. "
            "Nothing was read.",
            err=True,
        )
        return 1
    if names is not None and chunk_gb is not None:
        typer.echo("Error: --chunked works on a folder, not on chosen files.", err=True)
        return 1
    if not _note_path_ok(note, folder):
        return 1
    try:
        name = _into(folder, into)
        leave_out = (
            _leave_out(ignore, names) if use_settings_rules else rules.NO_RULES.adding(ignore)
        )
        if chunk_gb is not None:
            return _run_chunked(
                folder,
                dry_run,
                name,
                leave_out,
                chunks.chunk_bytes(chunk_gb),
                disk_usage,
                yes,
                overview,
                part_size,
                note,
                previews,
                speed_limit,
                pause_keys,
                sleep,
            )
        if dry_run:
            with catalog.open_read_only() as archive_catalog:
                expected = archive_job.local_bucket(archive_catalog.last_bucket())
                planned = _hash_and_plan(
                    folder, name, leave_out, archive_catalog, disk_usage, expected, names
                )
                if planned is None:
                    return 1
            _print_estimate(planned[1], archive_job.local_region(), part_size, previews)
            typer.echo("")
            typer.echo("Dry run: nothing was uploaded and nothing was changed.")
            return 0
        ready = _ready_to_upload(overview)
        if ready is None:
            return 1
        bucket = str(ready.connection.bucket)
        region = ready.connection.region
        s3 = ready.connection.client("s3")
        if not _check_marker(s3, bucket):
            return 1
        _sync_before_archive(s3, bucket)
        with catalog.open_read_only() as archive_catalog:
            planned = _hash_and_plan(
                folder, name, leave_out, archive_catalog, disk_usage, bucket, names
            )
        if planned is None:
            return 1
        hashes, archive_plan = planned
        estimate = _print_estimate(archive_plan, region, part_size, previews)
        if not archive.needs_work(archive_plan):
            typer.echo("")
            typer.echo("Nothing to upload: every file is already archived or listed above.")
            _save_under_lock(s3, bucket, region, folder, name)
            written = _report(folder, name, leave_out, note, hashes, bucket, names)
            typer.echo("")
            typer.echo(_LOCAL_FILES_UNCHANGED)
            return 1 if _left_out(hashes, archive_plan) or not written else 0
        if not yes and not _confirm(archive_plan, bucket, estimate):
            typer.echo("Nothing was uploaded and nothing was changed.")
            return 1
        typer.echo("")
        held = _take_lock(s3, bucket, "Nothing was uploaded.")
        if held is None:
            return 1
        todo = sum(
            1
            for entry in archive_plan.entries
            if entry.action not in (plan.Action.ALREADY_ARCHIVED, plan.Action.KEY_TOO_LONG)
        )
        saved: snapshot.Saved | None = None
        pacer = pacing.Pacer(speed_limit)
        if speed_limit is not None:
            typer.echo(f"Upload speed limited to {pacing.format_mbit(speed_limit)}.")
        listening = _start_pause_keys(pacer, pause_keys)
        try:
            with _staying_awake(announce=False), held.keep_alive():
                _ensure_readme(s3, bucket, region)
                with catalog.open_catalog() as archive_catalog:
                    result = archive.carry_out(
                        archive_plan,
                        s3,
                        bucket,
                        archive_catalog,
                        source=Path(os.path.abspath(folder)),
                        part_size=part_size,
                        progress=_print_progress(todo),
                        previews=previews,
                        pacer=pacer,
                        stop=lambda: held.lost,
                    )
                listening.set()
                code = _print_summary(result, archive_plan, hashes)
                if result.interrupted and held.lost:
                    code = _print_lost_lock()
                saved = _save_snapshot(s3, bucket, held)
                written = _report(folder, name, leave_out, note, hashes, bucket, names)
        finally:
            listening.set()
            _release(held, saved, bucket)
        typer.echo("")
        typer.echo(_LOCAL_FILES_UNCHANGED)
        return code or (0 if written else 1)
    except (
        plan.PlanError,
        catalog.CatalogError,
        config.ConfigError,
        scanner.ScanError,
    ) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1


@app.command("archive")
def archive_command(
    paths: Annotated[
        list[Path],
        typer.Argument(
            metavar="FOLDER | FILE...",
            help="The folder to archive, or one or more files of the same folder.",
        ),
    ],
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Scan, hash and show what would be archived, without uploading anything. "
            "Downloads cloud-only files to hash them.",
        ),
    ] = False,
    into: IntoOption = None,
    keep_name: KeepNameOption = True,
    collection: CollectionOption = None,
    ignore: Annotated[
        list[str] | None,
        typer.Option(
            "--ignore",
            help="Also leave out the files with this name, such as '*.bak', besides what the "
            "settings leave out. Can be repeated.",
        ),
    ] = None,
    yes: Annotated[
        bool, typer.Option("--yes", help="Upload without asking for confirmation.")
    ] = False,
    note: Annotated[
        Path | None,
        typer.Option(
            "--note",
            help="Also save a 'where did my files go' note to this new file, listing the "
            "files safe to delete and how to get them back. Never replaces a file.",
        ),
    ] = None,
    photo_previews: Annotated[
        bool,
        typer.Option(
            "--previews/--no-previews",
            help="Make a preview of each photo and of the first page of each PDF, kept in S3 "
            "Standard.",
        ),
    ] = True,
    preview_size: Annotated[
        PreviewSize,
        typer.Option(
            "--preview-size",
            help="Longer side of the photo and PDF previews, in pixels.",
        ),
    ] = PreviewSize.SMALL,
    clips: Annotated[
        bool,
        typer.Option(
            "--clips/--no-clips",
            help="Make a 480p preview clip of each video, kept in S3 Standard "
            "(needs macOS, or ffmpeg on Windows and Linux).",
        ),
    ] = True,
    clip_length: Annotated[
        ClipLength,
        typer.Option(
            "--clip-length",
            help="Length of the video preview clips, in seconds.",
        ),
    ] = ClipLength.SHORT,
    speed_limit: Annotated[
        float | None,
        typer.Option(
            "--speed-limit",
            min=pacing.MIN_MBIT,
            max=pacing.MAX_MBIT,
            help="Upload speed limit in megabits per second (Mbit/s), such as 10. "
            "In a terminal, Enter pauses and resumes the uploads.",
        ),
    ] = None,
    chunked: Annotated[
        bool,
        typer.Option(
            "--chunked",
            help="For iCloud Drive or Google Drive folders larger than the free disk space: "
            "download, archive and verify a few GB at a time, and wait between chunks while "
            "you free space. Never removes files itself.",
        ),
    ] = False,
    chunk_size: Annotated[
        float | None,
        typer.Option(
            "--chunk-size",
            min=chunks.MIN_CHUNK_GB,
            max=chunks.MAX_CHUNK_GB,
            help=f"Most GB to download per chunk (default {chunks.DEFAULT_CHUNK_GB:g}). "
            "Turns on --chunked.",
        ),
    ] = None,
) -> None:
    """Archive a folder, or files of one folder, to Deep Archive, verifying every file, then
    say which files are safe to delete. Never deletes local files."""
    try:
        target = scanner.choose(paths)
    except scanner.ScanError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    code = run_archive(
        target.folder,
        dry_run,
        _asked_into(target.folder, into, keep_name, collection),
        ignore or [],
        yes=yes,
        overview=status.overview,
        note=note,
        previews=media.Previews(
            photos=photo_previews,
            clips=clips,
            photo_size=int(preview_size.value),
            clip_seconds=int(clip_length.value),
        ),
        speed_limit=speed_limit,
        chunk_gb=chunk_size
        if chunk_size is not None
        else (chunks.DEFAULT_CHUNK_GB if chunked else None),
        names=target.names,
    )
    if code:
        raise typer.Exit(code=code)


@app.command("report")
def report_command(
    folder: Annotated[Path, typer.Argument(help="The archived folder to check.")],
    into: IntoOption = None,
    keep_name: KeepNameOption = True,
    collection: CollectionOption = None,
    ignore: Annotated[
        list[str] | None,
        typer.Option(
            "--ignore",
            help="Also leave out the files with this name, such as '*.bak', besides what the "
            "settings leave out. Can be repeated.",
        ),
    ] = None,
    note: Annotated[
        Path | None,
        typer.Option(
            "--note",
            help="Also save a 'where did my files go' note to this new file. "
            "Never replaces a file.",
        ),
    ] = None,
    offline: Annotated[
        bool,
        typer.Option(
            "--offline",
            help="Do not sign in or sync the catalog first: use this computer's catalog as it is.",
        ),
    ] = False,
) -> None:
    """Say which files of an archived folder are safe to delete: archived, verified and
    unchanged since (same size and modified time). Syncs the catalog with the bucket first
    when signed in, so files deleted from the archive elsewhere are not called safe. Reads no
    file content. Never deletes local files."""
    asked = _asked_into(folder, into, keep_name, collection)
    code = run_report(folder, asked, ignore or [], note, offline=offline, overview=status.overview)
    if code:
        raise typer.Exit(code=code)


def _print_results(results: search.Results) -> None:
    shown = len(results.items)
    if shown == results.total:
        typer.echo(f"{plural(results.total, 'file')} found in the bucket {results.bucket}.")
    else:
        first = results.offset + 1 if shown else results.offset
        typer.echo(
            f"{plural(results.total, 'file')} found in the bucket {results.bucket}; "
            f"showing {first} to {results.offset + shown}."
        )
    for hit in results.items:
        typer.echo(
            f"  {hit.date or '----------'}  {hit.kind:<5}  {format_size(hit.size):>11}  "
            f"{report.printable(f'{hit.collection}/{hit.path}')}"
        )
    if shown < results.total and results.offset + shown < results.total:
        typer.echo("Use --offset to see more, or add words and filters to narrow the search.")


def run_search(query: search.Query, bucket: str | None, as_json: bool) -> int:
    """Search the local catalog and print the files found. No AWS call. Returns the exit code."""
    try:
        with catalog.open_read_only() as archive_catalog:
            chosen = bucket or archive_catalog.last_bucket()
            results = search.search(archive_catalog, chosen, query)
    except (catalog.CatalogError, search.SearchError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    if as_json:
        typer.echo(json.dumps(results.as_dict(), ensure_ascii=False, indent=2))
    elif chosen is None:
        typer.echo("Nothing was archived from this computer yet: no bucket to search.")
    else:
        _print_results(results)
    return 0


@app.command("search")
def search_command(
    words: Annotated[
        list[str] | None,
        typer.Argument(help="Words to find in names and paths, such as: samui 2019 mp4."),
    ] = None,
    kind: Annotated[
        list[str] | None,
        typer.Option("--type", help="Only this type: photo, video or other. Can be repeated."),
    ] = None,
    date_from: Annotated[
        str | None, typer.Option("--from", help="First day, as YYYY-MM-DD.")
    ] = None,
    date_to: Annotated[str | None, typer.Option("--to", help="Last day, as YYYY-MM-DD.")] = None,
    min_size: Annotated[
        str | None, typer.Option("--min-size", help="Smallest size, such as 500KB or 10MB.")
    ] = None,
    max_size: Annotated[
        str | None, typer.Option("--max-size", help="Largest size, such as 1.5GB.")
    ] = None,
    camera: Annotated[
        str | None, typer.Option("--camera", help="Part of the camera name, such as iphone.")
    ] = None,
    folder: Annotated[
        str | None,
        typer.Option(
            "--folder",
            "--collection",
            help="Only this folder of the archive, such as photo/mobile, and those in it.",
        ),
    ] = None,
    status_option: Annotated[
        list[str] | None,
        typer.Option(
            "--status",
            help="Only files with this status: verified (the default), uploading or missing. "
            "Can be repeated.",
        ),
    ] = None,
    sort: Annotated[
        str,
        typer.Option(
            "--sort", help="newest (the default), oldest, path, largest, smallest or best."
        ),
    ] = "newest",
    limit: Annotated[
        int, typer.Option("--limit", help=f"Files to show, 1 to {search.MAX_LIMIT}.")
    ] = search.DEFAULT_LIMIT,
    offset: Annotated[int, typer.Option("--offset", help="Files to skip first.")] = 0,
    bucket: Annotated[
        str | None,
        typer.Option("--bucket", help="Bucket to search. Default: the last one archived to."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print the results as JSON.")] = False,
) -> None:
    """Find archived files by words in their names and paths, and by type, date, size, camera
    and folder. Reads the local catalog only: no AWS call, no sign-in."""
    try:
        query = search.make_query(
            words=" ".join(words or []),
            kinds=kind or [],
            date_from=date_from,
            date_to=date_to,
            min_size=min_size,
            max_size=max_size,
            camera=camera,
            folder=folder,
            statuses=status_option or [],
            sort=sort,
            limit=limit,
            offset=offset,
        )
    except search.SearchError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    code = run_search(query, bucket, as_json)
    if code:
        raise typer.Exit(code=code)


def run_preview(
    key: str,
    output: Path | None = None,
    overview: OverviewProvider = status.overview,
    cache: Path | None = None,
) -> int:
    """Fetch the largest preview of the archived file at ``key``. Returns the exit code.

    Signs in only when the local cache does not hold the preview yet. Never requests a restore.
    """
    if output is not None and os.path.lexists(output):
        typer.echo(f"Error: {output} already exists. IceDepot never replaces a file.", err=True)
        return 1

    def s3_for(bucket: str) -> Any:
        ready = _signed_in(overview)
        if ready is None:
            raise previews.PreviewError("Not signed in, and the preview is not saved locally.")
        if ready.connection.bucket != bucket:
            raise previews.OtherBucket(bucket, ready.connection.bucket)
        return ready.connection.client("s3")

    try:
        with catalog.open_read_only() as archive_catalog:
            found = [
                item
                for item in archive_catalog.all_objects()
                if item.key == key and item.status == "verified"
            ]
            if not found:
                typer.echo(f"Error: {key} is not in the catalog as an archived file.", err=True)
                return 1
            item = found[-1]
            variant = previews.best_variant(archive_catalog, item.id)
            if variant is None:
                typer.echo(f"Error: {key} has no thumbnail or preview.", err=True)
                return 1
            keeper = preview_cache.Keeper(cache, start=preview_cache.at_once)
            local = previews.fetch(
                archive_catalog,
                item.sha256,
                variant,
                s3_for=s3_for,
                root=cache,
                saved=keeper.saved,
            )
    except (catalog.CatalogError, previews.PreviewError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    typer.echo(f"Preview ({variant}) of {key}: {local}")
    if output is not None:
        try:
            with local.open("rb") as source, output.open("xb") as copy:
                shutil.copyfileobj(source, copy)
        except FileExistsError:
            typer.echo(f"Error: {output} already exists. IceDepot never replaces a file.", err=True)
            return 1
        except OSError as error:
            typer.echo(f"Error: {output} cannot be written: {error.strerror or error}.", err=True)
            return 1
        typer.echo(f"Copied to {output}.")
    return 0


@app.command("preview")
def preview_command(
    key: Annotated[str, typer.Argument(help="The archived file's key, such as data/trips/a.jpg.")],
    output: Annotated[
        Path | None,
        typer.Option("--output", help="Also copy the preview to this new file. Never replaces."),
    ] = None,
) -> None:
    """Fetch the preview of an archived file (video clip, photo preview or thumbnail) without
    a restore, and print where it is saved."""
    code = run_preview(key, output, status.overview)
    if code:
        raise typer.Exit(code=code)


@app.command("settings")
def settings_command(
    preview_limit: Annotated[
        str | None,
        typer.Option(
            "--preview-limit",
            metavar="GB",
            help="The most room the previews saved on this computer may take, from "
            f"{config.MIN_PREVIEW_LIMIT:,} to {config.MAX_PREVIEW_LIMIT:,} GB.",
        ),
    ] = None,
    leave_out: Annotated[
        list[str] | None,
        typer.Option(
            "--leave-out",
            metavar="NAME",
            help="Do not archive the files with this name, such as '*.bak'. Can be repeated.",
        ),
    ] = None,
    keep: Annotated[
        list[str] | None,
        typer.Option("--keep", metavar="NAME", help="Take back a --leave-out."),
    ] = None,
    leave_out_type: Annotated[
        list[str] | None,
        typer.Option(
            "--leave-out-type",
            metavar="TYPE",
            help=f"Do not archive the files of this type: {', '.join(rules.TYPES)}. "
            "Can be repeated.",
        ),
    ] = None,
    keep_type: Annotated[
        list[str] | None,
        typer.Option("--keep-type", metavar="TYPE", help="Take back a --leave-out-type."),
    ] = None,
    smaller_than: Annotated[
        str | None,
        typer.Option(
            "--smaller-than",
            metavar="SIZE",
            help="Do not archive files smaller than this, such as 100KB. 'none' for no limit.",
        ),
    ] = None,
    larger_than: Annotated[
        str | None,
        typer.Option(
            "--larger-than",
            metavar="SIZE",
            help="Do not archive files larger than this, such as 4GB. 'none' for no limit.",
        ),
    ] = None,
) -> None:
    """Show or change the settings of IceDepot on this computer. Makes no AWS call.

    Previews you have looked at are saved on this computer. When they take more than the limit,
    the ones you looked at longest ago are removed. They are downloaded again when needed.

    Files you leave out are not read and not archived when you archive a folder. What is in the
    archive already stays there.
    """
    keeper = preview_cache.Keeper()
    changes = (leave_out, keep, leave_out_type, keep_type, smaller_than, larger_than)
    try:
        limit = None if preview_limit is None else config.validate_preview_limit(preview_limit)

        def changed(now: config.Settings) -> config.Settings:
            if limit is not None:
                now = replace(now, preview_limit_gb=limit)
            if any(change is not None for change in changes):
                chosen = now.leave_out.changed(
                    add=leave_out or [],
                    remove=keep or [],
                    add_types=leave_out_type or [],
                    remove_types=keep_type or [],
                    smaller_than=smaller_than,
                    larger_than=larger_than,
                )
                now = replace(now, leave_out=chosen)
            return now

        saved = config.change(changed)
    except (config.ConfigError, rules.RuleError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    except OSError as error:
        typer.echo(f"Error: the settings cannot be saved: {error.strerror or error}.", err=True)
        raise typer.Exit(code=1) from None
    if preview_limit is not None:
        done = keeper.make_room(preview_cache.limit_bytes(saved))
        typer.echo(f"The limit on the saved previews is now {saved.preview_limit:,} GB.")
        if done.removed:
            noun = "saved preview" if done.removed == 1 else "saved previews"
            freed = archive_job.format_size(done.freed)
            typer.echo(f"Removed {done.removed:,} {noun} ({freed}).")
        used = done.left
    else:
        used = preview_cache.usage(keeper.root)
    typer.echo(
        f"Saved previews: {archive_job.format_size(used)} of {saved.preview_limit:,} GB used, "
        f"in {keeper.root}"
    )
    if not saved.leave_out:
        typer.echo("Left out of the archive: only system and temporary files.")
        return
    typer.echo("Left out of the archive, besides system and temporary files:")
    for line in saved.leave_out.lines():
        typer.echo(f"  {report.printable(line)}")


def run_share(
    key: str,
    hours: int = share.DEFAULT_HOURS,
    preview: bool = False,
    overview: OverviewProvider = status.overview,
) -> int:
    """Make a share link to the archived file at ``key``. Returns the exit code.

    Reads only (one HeadObject, one AssumeRole); the link is printed once and never stored.
    """
    try:
        share.check_hours(hours)
    except share.ShareError as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    ready = _signed_in(overview)
    if ready is None:
        return 1
    try:
        with catalog.open_read_only() as archive_catalog:
            link = share.make_link(
                archive_catalog, ready.connection, key, hours=hours, preview=preview
            )
    except (catalog.CatalogError, share.ShareError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    what = "the restored file" if link.is_original else f"the {link.what} preview of"
    typer.echo(f"Share link to {what} {report.printable(link.name)} ({report.printable(key)}):")
    typer.echo(link.url)
    typer.echo(share.end_text(link))
    shortened = share.shortened_text(link)
    if shortened:
        typer.echo(shortened)
    typer.echo(share.COST_TEXT)
    return 0


@app.command("share")
def share_command(
    key: Annotated[str, typer.Argument(help="The archived file's key, such as data/trips/a.jpg.")],
    hours: Annotated[
        int,
        typer.Option(
            "--hours",
            help=f"How long the link works, {share.MIN_HOURS} to {share.MAX_HOURS} hours.",
        ),
    ] = share.DEFAULT_HOURS,
    preview: Annotated[
        bool,
        typer.Option(
            "--preview",
            help="Share the file's preview (video clip, photo preview or thumbnail), which "
            "needs no restore. Default: the file itself, which must be restored first.",
        ),
    ] = False,
) -> None:
    """Make a time-limited web link to a restored file or to its preview, to send to family.
    Anyone with the link can download that one file until the link ends."""
    code = run_share(key, hours, preview, status.overview)
    if code:
        raise typer.Exit(code=code)


@app.command("snapshot")
def snapshot_command() -> None:
    """Save a copy of the local catalog to the bucket now (archive runs do this by themselves).
    Keeps the newest 10."""
    code = run_snapshot(status.overview)
    if code:
        raise typer.Exit(code=code)


@app.command("sync")
def sync_command() -> None:
    """Sync this computer's catalog with the bucket: download the newest one, send this one,
    or merge both. Only the catalog is changed, never the archived files."""
    code = run_sync(status.overview)
    if code:
        raise typer.Exit(code=code)


@app.command("unlock")
def unlock_command(
    yes: Annotated[bool, typer.Option("--yes", help="Remove the lock without asking.")] = False,
) -> None:
    """Remove the archive lock left in the bucket by a run that stopped. Only use it when no
    IceDepot run is going on: a lock also clears by itself 15 minutes after a run stops."""
    code = run_unlock(yes, status.overview)
    if code:
        raise typer.Exit(code=code)


@app.command("rebuild-catalog")
def rebuild_catalog_command(
    from_manifests: Annotated[
        bool,
        typer.Option(
            "--from-manifests",
            help="Ignore the catalog snapshots: rebuild from the manifests and object "
            "metadata alone.",
        ),
    ] = False,
    snapshot_key: Annotated[
        str | None,
        typer.Option(
            "--snapshot",
            help="Start from this snapshot, such as _catalog/catalog-20261217T064209Z-3f9a1c"
            ".sqlite.gz. Default: the newest one that can be used.",
        ),
    ] = None,
    yes: Annotated[
        bool, typer.Option("--yes", help="Replace the local catalog without asking.")
    ] = False,
) -> None:
    """Rebuild the local catalog from the bucket: the newest snapshot, then the manifests and
    object metadata. Only reads the bucket. The current catalog is kept as a copy."""
    code = run_rebuild(from_manifests, snapshot_key, yes, status.overview)
    if code:
        raise typer.Exit(code=code)


def _print_audit(result: audit.AuditResult) -> None:
    typer.echo(f"Objects under data/ in the bucket: {result.bucket_objects}.")
    typer.echo(f"Objects recorded as archived in the local catalog: {result.catalog_objects}.")
    typer.echo(
        f"Manifests: {result.manifests}, listing {plural(result.manifest_objects, 'object')}."
    )
    typer.echo(f"Thumbnails and previews: {result.thumbnails}.")
    if result.checked_objects:
        typer.echo(f"Objects whose details were read: {result.objects_checked}.")
    for group in result.groups(problems=True):
        _print_list(f"Problem: {group.kind.title}", [f.line() for f in group.findings])
    for group in result.groups(problems=False):
        _print_list(f"Note: {group.kind.title}", [f.line() for f in group.findings])
    typer.echo("")
    typer.echo(result.summary())
    for hint in result.hints:
        typer.echo(hint)


def run_audit(
    check_objects: bool,
    as_json: bool,
    overview: OverviewProvider = status.overview,
) -> int:
    """Compare the bucket, the local catalog and the manifests. Returns the exit code."""
    ready = _signed_in(overview)
    if ready is None:
        return 1
    bucket = str(ready.connection.bucket)
    if not as_json:
        typer.echo(f"Auditing the bucket {bucket}. Nothing in it or in the catalog is changed.")
        if check_objects:
            typer.echo("Reading each object's details: one request per file, nothing restored.")
    try:
        with catalog.open_read_only() as local:
            result = audit.audit(
                ready.connection.client("s3"), bucket, local, check_objects=check_objects
            )
    except (audit.AuditError, catalog.CatalogError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    if as_json:
        typer.echo(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    else:
        _print_audit(result)
    return 0 if result.clean else 1


@app.command("audit")
def audit_command(
    check_objects: Annotated[
        bool,
        typer.Option(
            "--check-objects",
            help="Also read each archived object's details (one request per file) to compare "
            "its stored SHA-256 and checksum. Reads metadata only: nothing is restored.",
        ),
    ] = False,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the report as JSON instead of text.")
    ] = False,
) -> None:
    """Check that the bucket, the local catalog and the manifests agree, and report missing,
    extra or mismatched items. Only reads: nothing is changed. Exits with 1 on a problem."""
    code = run_audit(check_objects, as_json, status.overview)
    if code:
        raise typer.Exit(code=code)


def _file_line(item: browse.Item) -> str:
    return f"  {item.collection}/{item.path}  {format_size(item.size)}  {item.day}"


def _all_pages(read: Callable[[int], browse.Page]) -> Iterator[browse.Item]:
    """Every item of a paged listing, one page after another."""
    offset = 0
    while True:
        page = read(offset)
        yield from page.items
        offset += len(page.items)
        if not page.items or offset >= page.total:
            return


def _held(folder: browse.Folder) -> str:
    """What a folder holds, for a list."""
    if not folder.files:
        return "empty"
    return f"{plural(folder.files, 'file')}, {format_size(folder.size)}"


def run_folders(folder: str | None, path: str, s3: bool = False) -> int:
    """Print the folders at the top, or one folder's subfolders and files, or with ``s3`` where
    its files are in S3. Returns the exit code."""
    if os.name == "nt":  # there a path may be typed with backslashes; elsewhere one is a name's
        folder, path = (folder or "").replace("\\", "/"), path.replace("\\", "/")
    collection, _, path = f"{(folder or '').strip('/')}/{path}".partition("/")
    try:
        with catalog.open_read_only() as archive_catalog:
            bucket = archive_catalog.last_bucket()
            if s3 and not collection:
                typer.echo("Error: name a folder, such as photo/mobile.", err=True)
                return 1
            if not collection:
                found = browse.collections(archive_catalog, bucket)
                if not found:
                    typer.echo("Nothing is archived yet.")
                    return 0
                _print_list(
                    f"Folders in {bucket}",
                    [f"{c.name}  {_held(c)}" for c in found],
                )
                return 0
            view = browse.folder(archive_catalog, bucket, collection, path)
            if s3:
                return _print_in_s3(archive_catalog, bucket or "", (collection, view.path))
            files = list(
                _all_pages(
                    lambda offset: (
                        browse.folder(
                            archive_catalog,
                            bucket,
                            collection,
                            path,
                            offset=offset,
                            limit=browse.MAX_PAGE_SIZE,
                        ).files
                    )
                )
            )
    except browse.BrowseError as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    except catalog.CatalogError as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    place = f"{collection}/{view.path}" if view.path else collection
    typer.echo(
        f"{report.printable(place)}: {plural(len(view.folders), 'folder')}, "
        f"{plural(len(files), 'file')}."
    )
    if view.folders:
        _print_list(
            "Folders",
            [f"{f.name}/  {_held(f)}" for f in view.folders],
        )
    if files:
        _print_list("Files", [_file_line(item).strip() for item in files])
    return 0


def _print_in_s3(archive_catalog: catalog.Catalog, bucket: str, folder: tuple[str, str]) -> int:
    """Print the S3 folders that hold the files of a folder. Returns the exit code."""
    name = report.printable(places.join(*folder))
    found = s3_folders.find(archive_catalog, bucket, folder).folders
    if not found:
        typer.echo(f"{name} is empty: S3 holds nothing for it.")
        return 0
    typer.echo(f"The files of {name} are in {plural(len(found), 'S3 folder')}:")
    for one in found:
        held = f" of the {one.holds:,} in it" if one.holds > one.files else ""
        typer.echo(f"\n{report.printable(one.prefix)}  {plural(one.files, 'file')}{held}")
        typer.echo(one.url)
    return 0


def run_timeline(month: str | None) -> int:
    """Print the months with archived files, or one month's files. Returns the exit code."""
    try:
        with catalog.open_read_only() as archive_catalog:
            bucket = archive_catalog.last_bucket()
            if not month:
                months = browse.timeline(archive_catalog, bucket)
                if not months:
                    typer.echo("Nothing is archived yet.")
                    return 0
                _print_list(
                    "Months with archived files, newest first",
                    [f"{m.key}  {plural(m.files, 'file')}" for m in months],
                )
                return 0
            year, number = browse.parse_month(month)
            files = list(
                _all_pages(
                    lambda offset: browse.month(
                        archive_catalog,
                        bucket,
                        year,
                        number,
                        offset=offset,
                        limit=browse.MAX_PAGE_SIZE,
                    )
                )
            )
    except (browse.BrowseError, catalog.CatalogError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    if not files:
        typer.echo(f"No archived file is dated {year:04d}-{number:02d}.")
        return 0
    _print_list(
        f"{plural(len(files), 'file')} dated {year:04d}-{number:02d}, oldest first",
        [_file_line(item).strip() for item in files],
    )
    return 0


@app.command("folders")
def folders_command(
    folder: Annotated[
        str | None,
        typer.Argument(help="A folder, such as photo/mobile. Default: list those at the top."),
    ] = None,
    path: Annotated[str, typer.Argument(help="A folder inside it.")] = "",
    s3: Annotated[
        bool,
        typer.Option("--s3", help="Show where its files are in S3, with links to the AWS console."),
    ] = False,
) -> None:
    """List the archive by folder: those at the top, or one folder's subfolders and files.
    Reads the local catalog only: no AWS call."""
    code = run_folders(folder, path, s3)
    if code:
        raise typer.Exit(code=code)


@app.command("timeline")
def timeline_command(
    month: Annotated[
        str | None,
        typer.Argument(help="A month, written YYYY-MM. Default: list the months."),
    ] = None,
) -> None:
    """List archived files by capture date: the months, or one month's files, oldest first.
    Reads the local catalog only: no AWS call."""
    code = run_timeline(month)
    if code:
        raise typer.Exit(code=code)


from icedepot.cli.restore import restore_app  # noqa: E402 - needs the helpers above

app.add_typer(restore_app, name="restore")

from icedepot.cli.photos import photos_app  # noqa: E402 - uses the helpers above

app.add_typer(photos_app, name="photos")

from icedepot.cli.delete import delete_command  # noqa: E402 - uses the helpers above

app.command("delete")(delete_command)

from icedepot.cli.delete_sign_in import (  # noqa: E402 - uses the helpers above
    delete_sign_in_command,
)

app.command("delete-sign-in")(delete_sign_in_command)

from icedepot.cli.remove_path import remove_path_command  # noqa: E402 - uses the helpers above

app.command("remove-path")(remove_path_command)

from icedepot.cli.move import (  # noqa: E402 - uses the helpers above
    move_command,
    new_folder_command,
    remove_folder_command,
)

app.command("move")(move_command)
app.command("new-folder")(new_folder_command)
app.command("remove-folder")(remove_folder_command)
