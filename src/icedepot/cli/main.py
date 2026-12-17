# SPDX-License-Identifier: Apache-2.0
"""The `icedepot` command."""

import socket
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from icedepot import setup_guide
from icedepot.core import auth, catalog, config, health, plan, scanner, status
from icedepot.web.app import OverviewProvider, create_app
from icedepot.web.settings import LOOPBACK_HOST, ServerSettings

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


def bind_socket(port: int) -> socket.socket:
    """Open a listening socket on 127.0.0.1 only. Port 0 picks a free port.

    Raises OSError if the port is taken.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # Refuse to share the port with another program (Windows only).
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Allow a quick restart on the same port; a port in active use is still refused.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((LOOPBACK_HOST, port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    sock.set_inheritable(True)
    return sock


def make_server(
    settings: ServerSettings, overview: OverviewProvider = status.overview
) -> uvicorn.Server:
    config = uvicorn.Config(
        create_app(settings, overview),
        log_level="warning",
        access_log=False,
        server_header=False,
        date_header=False,
    )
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


def run_server(server: uvicorn.Server, sock: socket.socket) -> None:
    """Run until Ctrl+C. Kept separate so tests can replace it."""
    server.run(sockets=[sock])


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
        serve(no_browser=False, port=0)


@app.command()
def serve(
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Print the link but do not open a browser.")
    ] = False,
    port: Annotated[
        int,
        typer.Option(
            "--port", min=0, max=65535, help="Port on 127.0.0.1 (default: a random free port)."
        ),
    ] = 0,
) -> None:
    """Start the local web interface on 127.0.0.1 and open it in the browser."""
    try:
        sock = bind_socket(port)
    except OSError as error:
        typer.echo(
            f"Error: cannot listen on 127.0.0.1 port {port}: {error.strerror or error}", err=True
        )
        typer.echo("Choose another port with --port, or leave it out to use a free one.", err=True)
        raise typer.Exit(code=1) from None

    settings = ServerSettings(port=sock.getsockname()[1])
    server = make_server(settings)
    typer.echo(f"IceDepot {version('icedepot')} is running. Open this link in your browser:")
    typer.echo(f"  {settings.launch_url}")
    typer.echo("The link works only for this run. Press Ctrl+C to stop.")
    if not no_browser:
        open_browser_when_started(server, settings.launch_url)
    try:
        run_server(server, sock)
    finally:
        sock.close()
    typer.echo("IceDepot stopped.")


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
    saved = config.Settings()
    if region is not None:
        try:
            config.validate_region(region)
            saved = config.load()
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
        path = config.save(config.Settings(region=region, account_id=saved.account_id))
        typer.echo(f"Region {region} saved in {path}.")
    typer.echo("IceDepot never asks for your AWS password: you type it only on AWS's own pages.")
    typer.echo("")
    _print_steps(setup_guide.steps())


_SIGN_IN_TEXT = {
    auth.SignIn.NOT_SIGNED_IN: "Not signed in to AWS.",
    auth.SignIn.OFFLINE: "AWS cannot be reached. Check your internet connection.",
    auth.SignIn.ROOT: "Signed in as the root user. IceDepot never uses it: sign in as your "
    "everyday IceDepot user.",
    auth.SignIn.SETUP_MISSING: "Signed in, but the IceDepot setup is not done in this account "
    "yet, or this user may not use it. Run `icedepot setup aws`.",
}


def run_status(overview: OverviewProvider = status.overview) -> int:
    """Print sign-in and bucket health. Returns the exit code. Kept separate for tests."""
    result = overview()
    connection = result.connection
    if connection.state is auth.SignIn.READY and connection.identity is not None:
        typer.echo(
            f"Signed in to AWS account {connection.identity.account_id} as "
            f"{connection.identity.name}. Region {connection.region}, bucket {connection.bucket}."
        )
    else:
        typer.echo(_SIGN_IN_TEXT[connection.state])
        if connection.detail:
            typer.echo(connection.detail)
        if connection.state is auth.SignIn.NOT_SIGNED_IN:
            typer.echo("")
            _print_steps(setup_guide.sign_in_steps())
        return 1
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
    """Show who is signed in to AWS and check the archive bucket. Only reads."""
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
        typer.echo(f"  {line}")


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


def run_scan(
    folder: Path,
    hash_files: bool,
    ignore: list[str],
    disk_usage: Callable[[Path], int] | None = None,
) -> int:
    """Scan, and hash if asked. Returns the exit code. Kept separate for tests."""
    try:
        result = scanner.scan(folder, extra_ignore=ignore)
    except scanner.ScanError as error:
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


def _hash_or_report(
    result: scanner.ScanResult, disk_usage: Callable[[Path], int] | None
) -> scanner.HashResult | None:
    """Hash the files, or print why there is not enough space and return None."""
    try:
        return scanner.hash_files(result, disk_usage=disk_usage)
    except scanner.NotEnoughSpace as error:
        typer.echo("", err=True)
        typer.echo(
            f"Error: not enough free space to read the cloud-only files. They need "
            f"{format_size(error.needed)} free (including 1 GB to spare), and the disk has "
            f"{format_size(error.free)} free. Nothing was read.",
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
        typer.Option("--ignore", help="Extra file name pattern to ignore, such as '*.bak'."),
    ] = None,
) -> None:
    """List the files IceDepot would archive from a folder. Only reads; no AWS call."""
    code = run_scan(folder, hash_files, ignore or [])
    if code:
        raise typer.Exit(code=code)


def _print_plan(archive_plan: plan.ArchivePlan) -> None:
    upload = plan.Action.UPLOAD
    typer.echo("")
    typer.echo(f"Archive plan for the collection {archive_plan.collection!r}:")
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


def run_archive(
    folder: Path,
    dry_run: bool,
    collection: str | None,
    ignore: list[str],
    disk_usage: Callable[[Path], int] | None = None,
) -> int:
    """Plan an archive of the folder. Returns the exit code. Kept separate for tests."""
    if not dry_run:
        typer.echo(
            "Error: uploading is not built yet. Run with --dry-run to see what would be "
            "archived. Nothing was read.",
            err=True,
        )
        return 2
    try:
        name = plan.collection_name(folder, collection)
        with catalog.open_read_only() as archive_catalog:
            result = scanner.scan(folder, extra_ignore=ignore)
            _print_scan(result)
            hashes = _hash_or_report(result, disk_usage)
            if hashes is None:
                return 1
            _print_hashes(hashes)
            _print_plan(plan.build_plan(hashes, name, archive_catalog))
    except (plan.PlanError, catalog.CatalogError, scanner.ScanError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    typer.echo("")
    typer.echo("Dry run: nothing was uploaded and nothing was changed.")
    return 0


@app.command("archive")
def archive_command(
    folder: Annotated[Path, typer.Argument(help="The folder to archive.")],
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Scan, hash and show what would be archived, without uploading anything. "
            "Downloads cloud-only files to hash them.",
        ),
    ] = False,
    collection: Annotated[
        str | None,
        typer.Option("--collection", help="Collection name. Default: the folder's name."),
    ] = None,
    ignore: Annotated[
        list[str] | None,
        typer.Option("--ignore", help="Extra file name pattern to ignore, such as '*.bak'."),
    ] = None,
) -> None:
    """Archive a folder to Deep Archive. For now only --dry-run. Never deletes local files."""
    code = run_archive(folder, dry_run, collection, ignore or [])
    if code:
        raise typer.Exit(code=code)
