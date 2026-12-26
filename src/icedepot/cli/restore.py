# SPDX-License-Identifier: Apache-2.0
"""`icedepot restore`: the restore basket, requests and status (specs/restore-requests).

Filling and showing the basket read the local catalog and ``restores.sqlite`` only: no AWS call.
Requests and status checks need a sign-in. A request costs money, so it shows the estimate and
asks first.
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from icedepot.core import browse, catalog, cost, download, restore, search, status
from icedepot.core.report import printable

restore_app = typer.Typer(
    help="Bring archived files back: fill a restore basket, request it, follow its status.",
    no_args_is_help=True,
)

TierOption = Annotated[
    str, typer.Option("--tier", help="Bulk (the default, within 48 hours) or Standard (12 hours).")
]
DaysOption = Annotated[
    int,
    typer.Option(
        "--days",
        help=f"Days to keep the restored copy, {cost.MIN_DAYS} to {cost.MAX_DAYS}.",
    ),
]
FreeOption = Annotated[
    bool,
    typer.Option(
        "--free-only",
        help="Free-download mode: stay within the free 100 GB of downloads this month.",
    ),
]
BucketOption = Annotated[
    str | None,
    typer.Option("--bucket", help="Bucket of the basket. Default: the last one archived to."),
]


def _cli() -> Any:
    # The shared helpers live in cli/main.py, which imports this module at its end.
    from icedepot.cli import main

    return main


def _fail(message: str) -> typer.Exit:
    typer.echo(f"Error: {message}", err=True)
    return typer.Exit(code=1)


def _bucket(cat: catalog.Catalog, bucket: str | None) -> str:
    chosen = bucket or cat.last_bucket()
    if chosen is None:
        raise _fail("Nothing was archived from this computer yet: no bucket to restore from.")
    return chosen


def _time(text: str | None) -> str:
    """An ISO time in UTC, shown in the local time zone, to the minute."""
    if not text:
        return "-"
    moment = datetime.fromisoformat(text).astimezone()
    return f"{moment:%Y-%m-%d %H:%M}"


def _print_estimate(found: cost.RestoreEstimate | None, files: int) -> None:
    size = _cli().format_size
    money = cost.format_money
    if found is None:
        typer.echo("Cost estimate not available: IceDepot has no rates for this region.")
        return
    typer.echo(
        f"Estimate for {_cli().plural(files, 'file')}, {size(found.bytes)}, {found.tier} tier, "
        f"copy kept {_cli().plural(found.days, 'day')}: {money(found.total)} "
        f"(rates of {found.prices.region}, checked {found.prices.checked})."
    )
    typer.echo(f"  Retrieval:       {money(found.retrieval)}")
    typer.echo(f"  Restore requests: {money(found.requests)}")
    typer.echo(f"  Temporary copy:  {money(found.copy)}")
    typer.echo(f"  Downloads:       {money(found.downloads + found.transfer)}")
    if found.transfer:
        typer.echo(
            f"  ({found.charged_gb:.1f} GB above the free {found.free_gb:.1f} GB left this month "
            "are charged.)"
        )
    else:
        typer.echo(
            f"  (Downloads fit in the free {found.free_gb:.1f} GB left this month, if this "
            "account has not used it elsewhere.)"
        )
    typer.echo(f"Files should be ready within {found.hours} hours of the request.")


def _print_allowance(store: restore.Store) -> None:
    left = restore.free_left(store, datetime.now(UTC))
    typer.echo(
        f"Free downloads left this month: {restore.gigabytes(left)} of "
        f"{restore.gigabytes(cost.free_download_bytes())} (counting only IceDepot's downloads on "
        "this computer)."
    )


def _print_items(basket: restore.Basket, limit: int = 50) -> None:
    size = _cli().format_size
    for item in basket.items[:limit]:
        line = f"  {item.state:<9}  {size(item.size):>11}  {printable(item.key)}"
        if item.state == restore.READY and item.expires_at:
            line += f"  (copy until {_time(item.expires_at)})"
        if item.error:
            line += f"  ({printable(item.error)})"
        typer.echo(line)
    if len(basket.items) > limit:
        typer.echo(f"  ... and {len(basket.items) - limit} more.")


def _print_basket_status(basket: restore.Basket, show_items: bool) -> None:
    plural = _cli().plural
    counts = basket.counts()
    parts = [
        f"{counts[state]} {state}"
        for state in (restore.REQUESTED, restore.READY, restore.EXPIRED, restore.FAILED)
        if counts[state]
    ]
    typer.echo(
        f"Basket {basket.id}: {basket.state}. {plural(basket.files, 'file')}, "
        f"{_cli().format_size(basket.bytes)}, {basket.tier}, copy kept "
        f"{plural(basket.days or 0, 'day')}."
    )
    typer.echo(f"  {', '.join(parts) or 'nothing requested yet'}.")
    typer.echo(
        f"  Requested {_time(basket.requested_at)}; should be ready by {_time(basket.ready_by)}."
    )
    if basket.earliest_expiry:
        typer.echo(f"  First restored copy expires {_time(basket.earliest_expiry)}.")
    typer.echo(f"  Last checked with S3: {_time(basket.checked_at)}.")
    if show_items:
        _print_items(basket)


@restore_app.command("add")
def add_command(
    keys: Annotated[
        list[str] | None,
        typer.Argument(help="Keys of archived files, such as data/trips/a.jpg."),
    ] = None,
    folder: Annotated[
        str | None,
        typer.Option(
            "--folder",
            help="Every file in a folder of the archive, such as photo/mobile, and below it. "
            "With --search: only in this folder.",
        ),
    ] = None,
    month: Annotated[
        str | None, typer.Option("--month", help="Every file dated in a month, YYYY-MM.")
    ] = None,
    words: Annotated[
        str | None,
        typer.Option("--search", help="Every file a search finds, such as: samui 2019."),
    ] = None,
    kind: Annotated[
        list[str] | None,
        typer.Option("--type", help="With --search: photo, video or other. Can be repeated."),
    ] = None,
    date_from: Annotated[
        str | None, typer.Option("--from", help="With --search: first day, YYYY-MM-DD.")
    ] = None,
    date_to: Annotated[
        str | None, typer.Option("--to", help="With --search: last day, YYYY-MM-DD.")
    ] = None,
    collection: Annotated[str | None, typer.Option("--collection", hidden=True)] = None,
    bucket: BucketOption = None,
) -> None:
    """Add archived files to the restore basket. Reads the local catalog only: no AWS call."""
    chosen = [
        bool(keys),
        folder is not None and words is None,  # with a search, it is one of its filters
        month is not None,
        words is not None,
    ]
    if sum(chosen) != 1:
        raise _fail("Give keys, or one of --folder, --month and --search.")
    try:
        with catalog.open_read_only() as cat, restore.open_store() as store:
            name = _bucket(cat, bucket)
            if keys:
                result = store.add_keys(cat, name, keys)
            else:
                if folder is not None and words is None:
                    collection_name, _, path = folder.strip().strip("/").partition("/")
                    ids = restore.folder_ids(cat, name, collection_name, path)
                elif month is not None:
                    year, number = browse.parse_month(month)
                    ids = restore.month_ids(cat, name, year, number)
                else:
                    query = search.make_query(
                        words=words or "",
                        kinds=kind or [],
                        date_from=date_from,
                        date_to=date_to,
                        folder=folder or collection,
                    )
                    ids = restore.search_ids(cat, name, query)
                if not ids:
                    raise _fail("No archived file found there.")
                result = store.add(cat, name, whole=ids)
            basket = store.open_basket(name)
    except (catalog.CatalogError, restore.RestoreError) as error:
        raise _fail(str(error)) from None
    except (browse.BrowseError, search.SearchError) as error:
        raise _fail(str(error)) from None
    typer.echo(result.summary())
    for key in result.not_archived[:10]:
        typer.echo(f"  Not archived in {name}: {printable(key)}")
    typer.echo(
        f"The basket holds {_cli().plural(basket.files, 'file')}, "
        f"{_cli().format_size(basket.bytes)}. See it with `icedepot restore show`."
    )


@restore_app.command("remove")
def remove_command(
    keys: Annotated[list[str], typer.Argument(help="Keys to take out of the basket.")],
    bucket: BucketOption = None,
) -> None:
    """Take files out of the restore basket. No AWS call."""
    try:
        with catalog.open_read_only() as cat, restore.open_store() as store:
            taken = store.remove(_bucket(cat, bucket), keys)
    except (catalog.CatalogError, restore.RestoreError) as error:
        raise _fail(str(error)) from None
    typer.echo(f"{_cli().plural(taken, 'file')} taken out of the restore basket.")


@restore_app.command("clear")
def clear_command(bucket: BucketOption = None) -> None:
    """Empty the restore basket. Requested baskets are kept. No AWS call."""
    try:
        with catalog.open_read_only() as cat, restore.open_store() as store:
            taken = store.clear(_bucket(cat, bucket))
    except (catalog.CatalogError, restore.RestoreError) as error:
        raise _fail(str(error)) from None
    typer.echo(f"The restore basket is empty ({_cli().plural(taken, 'file')} taken out).")


@restore_app.command("show")
def show_command(
    tier: TierOption = cost.BULK,
    days: DaysOption = cost.DEFAULT_DAYS,
    bucket: BucketOption = None,
) -> None:
    """Show the restore basket and what restoring it would cost. No AWS call."""
    try:
        with catalog.open_read_only() as cat, restore.open_store() as store:
            name = _bucket(cat, bucket)
            gone = store.tidy(cat, name)
            basket = store.open_basket(name)
            left = restore.free_left(store, datetime.now(UTC))
            found = restore.estimate(basket, catalog.bucket_region(name), tier, days, left)
            _print_gone(gone)
            if not basket.items:
                typer.echo("The restore basket is empty. Add files with `icedepot restore add`.")
                _print_allowance(store)
                return
            _print_allowance(store)
    except (catalog.CatalogError, restore.RestoreError, cost.RestoreEstimateError) as error:
        raise _fail(str(error)) from None
    typer.echo(
        f"Restore basket of {name}: {_cli().plural(basket.files, 'file')}, "
        f"{_cli().format_size(basket.bytes)}."
    )
    _print_items(basket)
    _print_estimate(found, basket.files)


def _print_gone(count: int) -> None:
    if count:
        verb = "was" if count == 1 else "were"
        typer.echo(
            f"{_cli().plural(count, 'file')} {verb} taken out of the restore basket: "
            f"{'it is' if count == 1 else 'they are'} not in the archive any more."
        )


def run_request(
    tier: str,
    days: int,
    yes: bool,
    basket_id: str | None,
    overview: Any = None,
    free_only: bool = False,
) -> int:
    """Request the open basket (or run a requested basket's request again). Exit code."""
    main = _cli()
    ready = main._signed_in(overview or status.overview)
    if ready is None:
        return 1
    bucket = ready.connection.bucket
    try:
        tier = cost.check_tier(tier)
        cost.check_days(days)
        with restore.open_store() as store:
            if basket_id is None:
                with contextlib.suppress(catalog.CatalogError), catalog.open_read_only() as cat:
                    _print_gone(store.tidy(cat, bucket))
                basket = store.open_basket(bucket)
            else:
                found = store.basket(basket_id)
                if found is None or found.bucket != bucket:
                    typer.echo(f"Error: no restore basket {basket_id} in {bucket}.", err=True)
                    return 1
                basket = found
            if not basket.items:
                typer.echo(
                    "The restore basket is empty. Add files with `icedepot restore add`.",
                    err=True,
                )
                return 1
            todo = [
                item for item in basket.items if item.state in (restore.IN_BASKET, restore.FAILED)
            ]
            if not todo:
                typer.echo(f"Every file of basket {basket.id} is requested already.")
                return 0
            if basket.requested_at is not None:
                tier, days = basket.tier or tier, basket.days or days
            left = restore.free_left(store, datetime.now(UTC))
            if free_only and basket.requested_at is None:
                todo, later = restore.free_choice(store, basket, datetime.now(UTC))
                if later:
                    typer.echo(
                        f"Free-download mode: {main.plural(len(later), 'file')} kept in the "
                        "basket for next month, beyond this month's free downloads."
                    )
            estimate = restore.estimate_items(todo, ready.connection.region, tier, days, left)
            typer.echo(
                f"Restore request for {main.plural(len(todo), 'file')} of {bucket}, "
                f"{main.format_size(sum(item.size for item in todo))}."
            )
            _print_estimate(estimate, len(todo))
            if not yes and not main._ask("Request this restore? It costs money."):
                typer.echo("Nothing was requested.")
                return 1
            result = restore.request(
                store,
                ready.connection.client("s3"),
                bucket,
                None if basket.requested_at is None else basket.id,
                tier=tier,
                days=days,
                free_only=free_only,
            )
    except (restore.RestoreError, cost.RestoreEstimateError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    typer.echo(
        f"Basket {result.basket.id}: {main.plural(result.requested, 'file')} requested, "
        f"{result.ready} already restored, {result.failed} refused."
    )
    if result.moved:
        typer.echo(
            f"{main.plural(result.moved, 'file')} kept in the restore basket for next month's "
            f"free downloads. Request the rest from "
            f"{restore.next_month_start(datetime.now(UTC))} with `icedepot restore request "
            "--free-only`."
        )
    for item in result.basket.items:
        if item.state == restore.FAILED:
            typer.echo(f"  Refused: {printable(item.key)} ({printable(item.error or '')})")
    if result.unmarked:
        files = main.plural(result.unmarked, "file")
        typer.echo(
            f"IceDepot could not tell the restore email about {files} already restored or refused, "
            "so this basket may get no email: follow it here instead."
        )
    typer.echo(
        f"Basket file: {result.basket.basket_key}. Should be ready by "
        f"{_time(result.basket.ready_by)}. Follow it with `icedepot restore status`."
    )
    return 1 if result.failed else 0


@restore_app.command("request")
def request_command(
    tier: TierOption = cost.BULK,
    days: DaysOption = cost.DEFAULT_DAYS,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before requesting.")] = False,
    basket_id: Annotated[
        str | None,
        typer.Option("--basket", help="Run a requested basket's request again for files left."),
    ] = None,
    free_only: FreeOption = False,
) -> None:
    """Ask S3 to restore the basket's files. Shows the cost and asks first: restores cost money."""
    code = run_request(tier, days, yes, basket_id, status.overview, free_only)
    if code:
        raise typer.Exit(code=code)


def run_status(basket_id: str | None, offline: bool, overview: Any = None) -> int:
    """Show requested baskets, checked with S3 unless ``offline``. Exit code."""
    baskets: list[restore.Basket | None] = []
    try:
        with restore.open_store() as store:
            if offline:
                if basket_id:
                    baskets.append(store.basket(basket_id))
                else:
                    baskets.extend(store.requested())
            else:
                ready = _cli()._signed_in(overview or status.overview)
                if ready is None:
                    return 1
                bucket = ready.connection.bucket
                ids = [basket_id] if basket_id else [b.id for b in store.requested(bucket)]
                s3 = ready.connection.client("s3")
                for one in ids:
                    found = store.basket(one)
                    if found is None or found.bucket != bucket:
                        baskets.append(None)
                    elif found.state == restore.ALL_EXPIRED:
                        baskets.append(found)
                    else:
                        baskets.append(restore.check(store, s3, one))
    except restore.RestoreError as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    if basket_id and (not baskets or baskets[0] is None):
        typer.echo(f"Error: no requested restore basket {basket_id} here.", err=True)
        return 1
    shown = [basket for basket in baskets if basket is not None]
    if not shown:
        typer.echo("No restore requested yet.")
        return 0
    for basket in shown:
        _print_basket_status(basket, show_items=basket_id is not None)
    return 0


@restore_app.command("status")
def status_command(
    basket_id: Annotated[
        str | None, typer.Argument(help="One basket. Default: every requested basket.")
    ] = None,
    offline: Annotated[
        bool, typer.Option("--offline", help="Show what was recorded, without asking S3.")
    ] = False,
) -> None:
    """Show where restore requests stand: in progress, ready (until when) or expired."""
    code = run_status(basket_id, offline, status.overview)
    if code:
        raise typer.Exit(code=code)


def _print_download(result: download.Result) -> None:
    main = _cli()
    plural = main.plural
    typer.echo(
        f"Basket {result.basket.id} in {result.folder}: "
        f"{plural(len(result.verified), 'file')} downloaded and verified, "
        f"{len(result.already) + result.done_before} already there, "
        f"{len(result.damaged)} damaged, {len(result.failed)} failed, "
        f"{result.not_ready} not ready, {len(result.waiting)} waiting for next month. "
        f"{main.format_size(result.fetched)} downloaded."
    )
    for key, path in result.damaged:
        typer.echo(
            f"  Damaged (SHA-256 differs from the archive): {printable(path)} ({printable(key)})"
        )
    for key, reason in result.failed:
        typer.echo(f"  Failed: {printable(key)} ({printable(reason)})")
    for path in result.earlier_damaged:
        typer.echo(
            f"  A damaged copy from before is still at {printable(path)}: you can delete it."
        )
    if result.damaged:
        typer.echo("Damaged copies are left where they are: delete them yourself.")
    if result.renamed:
        typer.echo(
            f"{plural(len(result.renamed), 'file')} got a new name, because Windows does not "
            "allow some characters in names (each became _). The archive keeps the original "
            "names:"
        )
        for key, path in result.renamed:
            typer.echo(f"  {printable(key)} -> {printable(path)}")
    if result.waiting:
        typer.echo(
            f"Free-download mode: {plural(len(result.waiting), 'file')} kept for next month's "
            f"free downloads, from {result.next_month}. The restored copies may expire before "
            "then: check their dates with `icedepot restore status`, or download without "
            "--free-only."
        )
    if result.not_ready:
        typer.echo("Files not ready yet: see `icedepot restore status`.")


def run_download(
    basket_id: str | None,
    folder: Path | None,
    free_only: bool,
    overview: Any = None,
) -> int:
    """Check a requested basket with S3, then download its ready files. Exit code."""
    ready = _cli()._signed_in(overview or status.overview)
    if ready is None:
        return 1
    bucket = ready.connection.bucket
    try:
        with restore.open_store() as store:
            if basket_id is None:
                baskets = store.requested(bucket)
                if not baskets:
                    typer.echo("Error: no restore requested yet in this bucket.", err=True)
                    return 1
                basket_id = baskets[0].id
            found = store.basket(basket_id)
            if found is None or found.bucket != bucket or found.requested_at is None:
                typer.echo(f"Error: no requested restore basket {basket_id} in {bucket}.", err=True)
                return 1
            s3 = ready.connection.client("s3")
            restore.check(store, s3, basket_id)
            target = folder or download.default_folder(basket_id)
            typer.echo(f"Downloading basket {basket_id} into {target}...")
            result = download.download(store, s3, basket_id, target, free_only=free_only)
    except (restore.RestoreError, download.DownloadError) as error:
        typer.echo(f"Error: {error}", err=True)
        return 1
    _print_download(result)
    return 0 if result.ok else 1


@restore_app.command("download")
def download_command(
    basket_id: Annotated[
        str | None,
        typer.Argument(help="A requested basket. Default: the most recent one."),
    ] = None,
    to: Annotated[
        Path | None,
        typer.Option(
            "--to",
            help="Folder to download into. Default: 'IceDepot restore <basket>' in Downloads.",
        ),
    ] = None,
    free_only: FreeOption = False,
) -> None:
    """Download restored files and check each one's SHA-256. Never overwrites a local file."""
    code = run_download(basket_id, to, free_only, status.overview)
    if code:
        raise typer.Exit(code=code)


@restore_app.command("list")
def list_command() -> None:
    """List requested baskets as recorded on this computer. No AWS call."""
    code = run_status(None, True)
    if code:
        raise typer.Exit(code=code)
