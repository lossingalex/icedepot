# SPDX-License-Identifier: Apache-2.0
"""The archive pages: pick a folder or files, see the plan and its cost, confirm, upload, read
the report.

specs/archive-page and specs/archive-reviews. The work itself is ``core.archive_job``, started by
``web.runner``; this module only renders its state. Pages refresh themselves while work
runs, so no script is needed. Local files are only read: the folder browser lists folder
and file names, and the note is sent to the browser to save, never written by IceDepot.
"""

from __future__ import annotations

import json
import logging
import math
import os
import posixpath
import re
import stat
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from importlib.metadata import version
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot.core import (
    archive,
    archive_job,
    catalog,
    config,
    destination,
    dropped,
    media,
    pacing,
    plan,
    report,
    reveal,
    scanner,
    sync,
)
from icedepot.core.processes import NO_WINDOW
from icedepot.web import folder_field, human
from icedepot.web.review_list import (
    bar,
    fingerprint,
    into_of,
    left_out_text,
    moving,
    progress,
    row,
)
from icedepot.web.runner import ArchiveRunner, Review, not_saved
from icedepot.web.security import CSRF_FIELD, csrf_ok, csrf_token
from icedepot.web.settings import ServerSettings

FolderPicker = Callable[[], str | None]
FilesPicker = Callable[[], list[str]]
DragReader = Callable[[], list[str]]
OpenCatalog = Callable[[], catalog.Catalog]

log = logging.getLogger(__name__)

MACOS = "darwin"
WINDOWS = "win32"
OSASCRIPT = "/usr/bin/osascript"
PICK_SCRIPT = 'POSIX path of (choose folder with prompt "Choose a folder to archive")'
# One path per line: a name with a line break in it is refused later, as not found.
PICK_FILES_SCRIPT = "\n".join(
    [
        'set chosen to choose file with prompt "Choose files to archive" '
        "with multiple selections allowed",
        'set found to ""',
        "repeat with one in chosen",
        "set found to found & POSIX path of one & linefeed",
        "end repeat",
        "return found",
    ]
)
PICK_TIMEOUT = 15 * 60
# The paths of the last drag: macOS keeps them on its drag pasteboard after the drop. JSON, since
# a name can hold a line break. Finder may name a file by its number: filePathURL gives the path.
LAST_DRAG_SCRIPT = """
ObjC.import("AppKit");
function run() {
  const board = $.NSPasteboard.pasteboardWithName("Apple CFPasteboard drag");
  const items = board.pasteboardItems.js || [];
  return JSON.stringify(items.map(function (item) {
    const url = item.stringForType("public.file-url");
    return url.isNil() ? null : $.NSURL.URLWithString(url).filePathURL.path.js;
  }));
}
"""
LAST_DRAG_TIMEOUT = 20
POWERSHELL = "powershell.exe"
# Windows' folder dialog, in front of other windows; prints the chosen folder in UTF-8
# (without a byte order mark, which Windows PowerShell adds otherwise).
WINDOWS_PICK_SCRIPT = "; ".join(
    [
        "Add-Type -AssemblyName System.Windows.Forms",
        "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false",
        "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; "
        "ShowInTaskbar = $false}",
        "$dialog = New-Object System.Windows.Forms.FolderBrowserDialog",
        "$dialog.Description = 'Choose a folder to archive'",
        "$dialog.ShowNewFolderButton = $false",
        "if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) "
        "{ $dialog.SelectedPath }",
        "$owner.Dispose()",
    ]
)
WINDOWS_PICK_FILES_SCRIPT = "; ".join(
    [
        "Add-Type -AssemblyName System.Windows.Forms",
        "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false",
        "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true; "
        "ShowInTaskbar = $false}",
        "$dialog = New-Object System.Windows.Forms.OpenFileDialog",
        "$dialog.Title = 'Choose files to archive'",
        "$dialog.Multiselect = $true",
        "$dialog.DereferenceLinks = $false",
        "if ($dialog.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) "
        "{ $dialog.FileNames }",
        "$owner.Dispose()",
    ]
)
PICK_LABELS = {MACOS: "Choose in Finder", WINDOWS: "Choose a folder"}
SHOW_LABELS = {MACOS: "Show in Finder", WINDOWS: "Show in File Explorer"}
PICK_FILES_LABELS = {MACOS: "Choose files in Finder", WINDOWS: "Choose files"}
# Chosen files travel in the page's address, and the folder browser lists this many files.
MAX_CHOSEN_URL = 30_000
MAX_LISTED_FILES = 500
TOO_MANY_FILES = (
    "Too many files to choose at once. Choose fewer, or archive the whole folder: files "
    "already archived are not uploaded again."
)
NOTE_NAME = "where-did-my-files-go.txt"
REFRESH_SECONDS = 2


def _run_dialog(command: list[str], timeout: float = PICK_TIMEOUT, **options: str) -> str:
    """Run a system dialog. What it printed, or "" when it was cancelled or failed."""
    try:
        done = subprocess.run(  # type: ignore[call-overload]  # noqa: S603 - fixed arguments
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            creationflags=NO_WINDOW,
            **options,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return str(done.stdout or "") if done.returncode == 0 else ""


def _run_powershell(script: str) -> str:
    command = [POWERSHELL, "-NoProfile", "-NonInteractive", "-STA", "-Command", script]
    return _run_dialog(command, encoding="utf-8", errors="replace").strip().lstrip("\ufeff")


def pick_with_finder() -> str | None:
    """Open macOS' folder dialog. The chosen folder, or None when cancelled or failed."""
    return _run_dialog([OSASCRIPT, "-e", PICK_SCRIPT]).strip() or None


def pick_with_windows_dialog() -> str | None:
    """Open Windows' folder dialog. The chosen folder, or None when cancelled or failed."""
    return _run_powershell(WINDOWS_PICK_SCRIPT).strip() or None


def pick_files_with_finder() -> list[str]:
    """Open macOS' file dialog. The chosen files, none when cancelled or failed."""
    return [line for line in _run_dialog([OSASCRIPT, "-e", PICK_FILES_SCRIPT]).split("\n") if line]


def pick_files_with_windows_dialog() -> list[str]:
    """Open Windows' file dialog. The chosen files, none when cancelled or failed."""
    return [line for line in _run_powershell(WINDOWS_PICK_FILES_SCRIPT).splitlines() if line]


def last_drag_on_macos() -> list[str]:
    """The paths of the last drag on this Mac. None when it had something that is no file here,
    or they cannot be read."""
    command = [OSASCRIPT, "-l", "JavaScript", "-e", LAST_DRAG_SCRIPT]
    try:
        paths = json.loads(_run_dialog(command, LAST_DRAG_TIMEOUT, encoding="utf-8"))
    except ValueError:
        return []
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        return []
    return paths


def system_drag_reader(system: str) -> DragReader | None:
    """How to read the paths of the last drag on ``system``, or None when it does not keep them."""
    return {MACOS: last_drag_on_macos}.get(system)


def system_picker(system: str) -> FolderPicker | None:
    """The native folder dialog of ``system``, or None when it has none."""
    return {MACOS: pick_with_finder, WINDOWS: pick_with_windows_dialog}.get(system)


def system_files_picker(system: str) -> FilesPicker | None:
    """The native file dialog of ``system``, or None when it has none."""
    return {MACOS: pick_files_with_finder, WINDOWS: pick_files_with_windows_dialog}.get(system)


def _logical_drives() -> int:
    """Windows' bit mask of drive letters in use (bit 0 is A:); 0 elsewhere."""
    if sys.platform == "win32":  # a literal, so type checkers on other systems skip it
        import ctypes

        return int(ctypes.windll.kernel32.GetLogicalDrives())
    return 0


def windows_drives(mask: int) -> list[str]:
    """The drive roots of a ``GetLogicalDrives`` mask: ``C:\\``, ``D:\\``..."""
    return [f"{chr(ord('A') + bit)}:\\" for bit in range(26) if mask >> bit & 1]


def browse(path: Path) -> tuple[list[str], list[str], str]:
    """Names of the folders and of the files inside ``path`` (hidden ones left out), and an
    error text. Reads names only.
    """
    folders: list[str] = []
    files: list[str] = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        folders.append(entry.name)
                    elif entry.is_file(follow_symlinks=False):
                        files.append(entry.name)
                except OSError:
                    continue
    except (OSError, ValueError) as error:  # ValueError: a path with a null character
        reason = getattr(error, "strerror", None) or error
        return [], [], f"This folder cannot be opened: {reason}."
    return sorted(folders, key=str.casefold), sorted(files, key=str.casefold), ""


@dataclass(frozen=True)
class RecentFolder:
    path: str
    into: str
    when: str


_DRIVE_PATH = re.compile(r"[A-Za-z]:[\\/](?![\\/])")
# Folders where macOS and Linux connect to the computer named by the next part of the path.
_AUTOMOUNTS = ("/net/", "/network/", "/system/volumes/data/net/")
MAX_LINKS = 40


def _is_automount(path: str) -> bool:
    return f"{path}/".lower().startswith(_AUTOMOUNTS)


def is_local_path(source: str, system: str = sys.platform) -> bool:
    """Whether ``source`` is a full path of this system that names no other computer."""
    if system == WINDOWS:
        # Drive letters only: every path that starts with two separators, or with a
        # separator and question marks, can name a server.
        return _DRIVE_PATH.match(source) is not None
    if not source.startswith("/") or source.replace("\\", "/").startswith("//"):
        return False
    return not _is_automount(posixpath.normpath(source))


def without_links(source: str) -> str | None:
    """The full path that ``source`` leads to on macOS and Linux, with every link followed.

    None when a link leads into a folder where the system connects to other computers: on a
    Mac, ``/Volumes/Macintosh HD`` is a link to ``/``. Links are followed one part at a time,
    and nothing inside such a folder is ever looked at.
    """
    here, links = "/", 0
    parts = source.split("/")[::-1]
    while parts:
        part = parts.pop()
        if part in ("", "."):
            continue
        if part == "..":
            here = posixpath.dirname(here)
            continue
        there = posixpath.join(here, part)
        if _is_automount(there):
            return None
        try:
            target = os.readlink(there)
        except OSError:  # not a link, or not there
            here = there
            continue
        except ValueError:  # not a path
            return None
        links += 1
        if links > MAX_LINKS:
            return None
        if target.startswith("/"):
            here = "/"
        parts += target.split("/")[::-1]
    return here


def on_this_computer(source: str) -> bool:
    """Whether a folder named in the catalog is on this computer.

    A catalog also lists folders of other computers, and can come from the bucket. Only full
    local paths are looked at: looking at a network path would connect to the computer it
    names.
    """
    if not is_local_path(source):
        return False
    folder = source if sys.platform == WINDOWS else without_links(source)
    return folder is not None and os.path.isdir(folder)


def recent_folders(batches: Iterable[catalog.Batch], limit: int = 5) -> list[RecentFolder]:
    """The folders of ``batches``, latest first, that are still on this computer."""
    found: dict[str, RecentFolder] = {}
    for batch in batches:
        source = batch.source
        if source not in found and on_this_computer(source):
            found[source] = RecentFolder(source, batch.collection, batch.started_at)
            if len(found) == limit:
                break
    return list(found.values())


def archived_before(open_catalog: OpenCatalog, folder: str) -> tuple[list[catalog.Batch], str]:
    """The latest runs of the last archived bucket, and where the files of ``folder`` went last,
    "" when that is not known."""
    try:
        with open_catalog() as cat:
            bucket = cat.last_bucket()
            last = destination.last_place(cat, bucket, _full(folder)) if folder else None
            return cat.recent_batches(bucket, 50), last or ""
    except catalog.CatalogError as error:
        log.warning("Archive page: what was archived before cannot be read: %s", error)
        return [], ""


def filled_in(last: str) -> str:
    return f"This folder went to {last} last time, so it is filled in."


def _full(folder: str) -> Path:
    return Path(os.path.abspath(os.path.expanduser(folder)))


def name_of(folder: str, chosen_files: bool = False) -> str | None:
    """The name of the folder in the form, which the archive can keep. None when none is given.
    For a file, or for ``chosen_files`` in the folder, it is the name of the folder they are in."""
    if not folder.strip():
        return None
    path = _full(folder.strip())
    if not chosen_files and is_local_path(str(path)):
        with suppress(scanner.ScanError):  # the review says what is wrong with it
            path = scanner.choose([path]).folder
    return path.name


def previews_of_form(fields: Mapping[str, str]) -> media.Previews:
    """The preview choices of the posted form. ValueError for a size it does not offer."""
    return media.Previews(  # a box left unticked is not sent at all
        photos="previews" in fields,
        clips="clips" in fields,
        photo_size=int(fields.get("preview_size", "") or media.DEFAULT_PHOTO_SIZE),
        clip_seconds=int(fields.get("clip_length", "") or media.DEFAULT_CLIP_SECONDS),
    )


@dataclass(frozen=True)
class Kept:
    """What the form keeps, in the page's address, while the person chooses a folder."""

    into: destination.Choice = destination.UNTOUCHED
    previews: media.Previews = media.ALL_PREVIEWS

    @classmethod
    def from_form(cls, fields: Mapping[str, str]) -> Kept:
        previews, keep_name = media.ALL_PREVIEWS, True
        if "preview_size" in fields:  # the form's own choices are there
            keep_name = "keep_name" in fields
            with suppress(ValueError):
                previews = previews_of_form(fields)
        typed = fields.get("into", "").strip()[: folder_field.MAX_TYPED]
        return cls(destination.Choice(typed, keep_name), previews)

    @classmethod
    def from_address(cls, params: Mapping[str, str]) -> Kept:
        """``params`` with "0" for a box without its tick, and nothing for the usual choice."""
        sent = {"preview_size": "", **params}
        for box in ("keep_name", "previews", "clips"):
            if sent.pop(box, "") != "0":
                sent[box] = "1"
        return cls.from_form(sent)

    @property
    def address(self) -> dict[str, str]:
        """What differs from an untouched form, as ``from_address`` reads it."""
        usual, mine = media.ALL_PREVIEWS, self.previews
        return {
            **({"into": self.into.typed} if self.into.typed else {}),
            **({} if self.into.keep_name else {"keep_name": "0"}),
            **({} if mine.photos else {"previews": "0"}),
            **(
                {}
                if mine.photo_size == usual.photo_size
                else {"preview_size": f"{mine.photo_size}"}
            ),
            **({} if mine.clips else {"clips": "0"}),
            **(
                {}
                if mine.clip_seconds == usual.clip_seconds
                else {"clip_length": f"{mine.clip_seconds}"}
            ),
        }

    @property
    def more(self) -> str:
        """The end of an address that already has a question mark."""
        return "&" + urlencode(self.address) if self.address else ""


UNTOUCHED = Kept()


@dataclass(frozen=True)
class Share:
    """One part of the bar that shows what a plan does with the files found."""

    kind: str
    label: str
    files: int
    size: int
    start: float  # where it starts and how wide it is, in percent of the bar
    width: float


def composition(archive_plan: plan.ArchivePlan) -> list[Share]:
    """What happens to the files of a plan, by size: uploaded, already there, or copies."""
    action = plan.Action
    parts = (
        ("upload", "To upload", (action.UPLOAD,)),
        ("already", "Already archived", (action.ALREADY_ARCHIVED,)),
        ("copies", "Copies, stored once", (action.DUPLICATE_OF_ARCHIVE, action.DUPLICATE_IN_BATCH)),
        ("left-out", "Left out", (action.KEY_TOO_LONG,)),
    )
    counted = []
    for kind, label, actions in parts:
        sizes = [entry.file.size for entry in archive_plan.entries if entry.action in actions]
        if sizes:
            counted.append((kind, label, len(sizes), sum(sizes)))
    total = sum(size for *_, size in counted)
    shares, start = [], 0.0
    for kind, label, files, size in counted:
        # Empty files only: every part gets its share of the number of files instead.
        width = 100 * size / total if total else 100 * files / len(archive_plan.entries)
        shares.append(Share(kind, label, files, size, round(start, 2), round(width, 2)))
        start += width
    return shares


def step_of(state: archive_job.State) -> int:
    """Which of the four steps a run is at: choose, review, upload, clean up."""
    phase = archive_job.Phase
    if state.result is not None and not state.running:
        return 4
    if state.phase in (phase.UPLOADING, phase.FINISHING):
        return 3
    if state.phase is phase.FAILED and state.plan is not None:
        return 3
    return 2


def time_left(seconds: float | None) -> str:
    """The time left in rough words: a guess should not look exact."""
    if seconds is None:
        return ""
    minutes = seconds / 60
    if minutes < 1:
        return "less than a minute left"
    if minutes < 60:
        return f"about {math.ceil(minutes)} min left"
    hours = minutes / 60
    if hours < 10:
        return f"about {int(hours)} h {int(minutes % 60 // 10 * 10)} min left"
    if hours < 48:
        return f"about {round(hours)} h left"
    return f"about {round(hours / 24)} days left"


def details(
    state: archive_job.State, safe_now: report.Report | None = None
) -> dict[str, dict[str, object]]:
    """Counts and lists the run page shows, worked out here to keep the template plain.
    ``safe_now`` is the safe-to-delete report made for this page."""
    result = state.result
    failed = (
        []
        if result is None
        else [f"{item.rel_path}: {item.outcome.value}, {item.detail}" for item in result.failures]
        + state.left_out
    )
    out: dict[str, dict[str, object]] = {
        "plan_counts": {},
        "plan_lists": {},
        "result_counts": {},
        "result_lists": {},
        "report_lists": {},
        "words": {
            "left_out": left_out_text(state, len(state.left_out)),
            "not_archived": left_out_text(state, len(failed)),
        },
    }
    archive_plan, listing, hashes = state.plan, state.scan, state.hashes
    if archive_plan is not None:
        out["plan_counts"] = {
            "upload": archive_plan.count(plan.Action.UPLOAD),
            "already": archive_plan.count(plan.Action.ALREADY_ARCHIVED),
            "dup_archive": archive_plan.count(plan.Action.DUPLICATE_OF_ARCHIVE),
            "dup_batch": archive_plan.count(plan.Action.DUPLICATE_IN_BATCH),
        }
        out["plan_lists"]["renamed"] = [f"{e.rel_path} -> {e.key}" for e in archive_plan.renamed]
        out["plan_lists"]["too_long"] = [
            e.rel_path for e in archive_plan.with_action(plan.Action.KEY_TOO_LONG)
        ]
    if listing is not None:
        out["plan_lists"].update(
            skipped=[f"{item.rel_path}: {item.reason.value}" for item in listing.skipped],
            cloud_only=[
                f"{item.rel_path} ({archive_job.format_size(item.size)})"
                for item in listing.cloud_only
            ],
            ignored=list(listing.ignored),
            ruled_out=[f"{item.file.rel_path}: {item.why}" for item in listing.ruled_out],
        )
    unreadable = [f"{i.rel_path}: {i.reason}" for i in listing.unreadable] if listing else []
    if hashes is not None:
        unreadable += [f"{i.rel_path}: {i.reason}" for i in hashes.unreadable]
        out["plan_lists"]["changed"] = [item.rel_path for item in hashes.changed]
    out["plan_lists"]["unreadable"] = unreadable
    if result is not None:
        out["result_counts"]["aliases"] = len(result.with_outcome(archive.Outcome.ALIAS))
        out["result_lists"] = {
            "without_preview": [
                f"{item.rel_path}: {item.preview_problem}" for item in result.without_preview
            ],
            "without_thumbnail": [
                f"{item.rel_path}: {item.thumbnail_problem}"
                + (
                    " (see Limitations in the README)"
                    if item.thumbnail_problem in media.LIMITATIONS
                    else ""
                )
                for item in result.without_thumbnail
            ],
            "renamed": [f"{item.rel_path} -> {item.key}" for item in result.renamed],
            "not_archived": failed,
        }
    if safe_now is not None:
        out["report_lists"] = {
            "folders": [f"{folder}/" for folder in safe_now.safe_folders],
            "loose": [item.rel_path for item in safe_now.loose_files],
            "keep": [f"{item.rel_path}: {item.text}" for item in safe_now.not_safe],
        }
    return out


def rules_in_words() -> list[str]:
    """What the settings leave out of the archive. Nothing when they cannot be read: the review
    of a folder then says so."""
    try:
        return config.load().leave_out.lines()
    except (config.ConfigError, OSError):
        return []


def is_gone(folder: Path) -> bool:
    """Whether the folder is not there, not only impossible to read now."""
    try:
        return not stat.S_ISDIR(os.stat(folder).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False


def report_now(
    review: Review, up_to_date: Callable[[str], bool]
) -> tuple[report.Report | None, str, bool]:
    """Which files are safe to delete now, or why that is not known, and whether the catalog was
    synced with ``up_to_date`` first: another computer may have deleted files from the archive."""
    folder = review.request.folder
    made = review.job.view().report
    if made is None:
        return None, "", True
    synced = made.bucket is not None and up_to_date(made.bucket)
    try:
        return review.job.report_now(), "", synced
    except (scanner.ScanError, catalog.CatalogError) as error:
        if is_gone(folder):
            gone = f"{folder} is not on this computer any more, so there is nothing to check."
            return None, gone, synced
        log.warning("Safe to delete: %s", error)
        # The reason in words of our own: the text of an error stays in the server's log.
        what = "the folder" if isinstance(error, scanner.ScanError) else "the catalog"
        return (
            None,
            f"IceDepot could not check what is safe to delete now: {what} cannot be read. "
            "Open this page again in a moment. The details are in the terminal window where "
            "IceDepot runs.",
            synced,
        )


async def form_lists(request: Request, token: str) -> dict[str, list[str]] | None:
    """Every value of the posted form fields, or None when the CSRF token is missing or wrong."""
    fields = parse_qs((await request.body()).decode("utf-8", errors="replace"))
    if not csrf_ok(token, fields.get(CSRF_FIELD, [""])[0]):
        return None
    return fields


async def form_fields(request: Request, token: str) -> dict[str, str] | None:
    """The posted form fields, or None when the CSRF token is missing or wrong."""
    fields = await form_lists(request, token)
    return None if fields is None else {name: values[0] for name, values in fields.items()}


MAX_DIGITS = 12  # of the number of a review
NO_FILE_TICKED = "Tick at least one file, or archive the whole folder."
# The answer to a cancelled dialog: with no content, the browser stays on the page as it is.
AS_IT_WAS = Response(status_code=204)
REFUSED = PlainTextResponse("This form expired. Reload the page and try again.\n", 403)


def add_archive_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    runner: ArchiveRunner,
    *,
    system: str = sys.platform,
    pick_folder: FolderPicker | None = None,
    pick_files: FilesPicker | None = None,
    last_drag: DragReader | None = None,
    drive_mask: Callable[[], int] | None = None,
    open_catalog: OpenCatalog = catalog.open_read_only,
    show_folder: reveal.Run = reveal.show,
    up_to_date: Callable[[str], bool] = lambda bucket: False,
) -> None:
    csrf = csrf_token(settings.token)
    picker = pick_folder if pick_folder is not None else system_picker(system)
    files_picker = pick_files if pick_files is not None else system_files_picker(system)
    drag_reader = last_drag if last_drag is not None else system_drag_reader(system)
    can_drop = system == MACOS and drag_reader is not None
    pick_label = PICK_LABELS.get(system)
    pick_files_label = PICK_FILES_LABELS.get(system)
    is_windows = system == WINDOWS
    drives_in_use = drive_mask if drive_mask is not None else _logical_drives

    def render(
        request: Request, name: str, context: dict[str, object], status_code: int = 200
    ) -> HTMLResponse:
        base = {"version": version("icedepot"), "csrf": csrf, "csrf_field": CSRF_FIELD}
        return templates.TemplateResponse(
            request, name, {**base, **context}, status_code=status_code
        )

    def to(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    def the_list() -> dict[str, object]:
        rows = [row(review, runner.uploading(review.id)) for review in runner.reviews()]
        waits = runner.paused_by
        return {
            "rows": rows,
            "moving": moving(rows),
            "waits": waits,
            "reviews_problem": runner.problem,
            "mark": fingerprint((rows, waits)),
        }

    def asked(number: str) -> Review | None:
        """The review a page or a form names, or the one at work when it names none."""
        if not number:
            return runner.current
        known = number.isascii() and number.isdigit() and len(number) <= MAX_DIGITS
        return runner.find(int(number)) if known else None

    def page_of(review: Review | None, more: str = "") -> RedirectResponse:
        return to(f"/archive/run?id={review.id}{more}" if review is not None else "/archive")

    async def named(request: Request) -> tuple[dict[str, str], Review | None] | None:
        """The fields of a form about one review, and that review. None when it is refused."""
        fields = await form_fields(request, settings.token)
        if fields is None:
            return None
        return fields, asked(fields["id"]) if fields.get("id") else None

    def folders_there() -> dict[str, int]:
        return folder_field.folders_there(open_catalog, map(into_of, runner.reviews()))

    def form_page(
        request: Request,
        folder: str = "",
        kept: Kept = UNTOUCHED,
        error: str = "",
        code: int = 200,
        files: list[str] | None = None,
        ticked: list[str] | None = None,
    ) -> HTMLResponse:
        """The list and the form. ``ticked`` are the chosen ``files`` with their box ticked
        (default: all). A form not touched yet gets the folder that ``folder`` went to last."""
        batches, last = archived_before(open_catalog, folder)
        name = name_of(folder, bool(files))
        before = destination.choice_for(last, name or "") if last else None
        if before is not None and kept.into == destination.UNTOUCHED:
            kept = replace(kept, into=before)
        several = len(files or []) > 1
        it = "them" if several else "it"
        return render(
            request,
            "archive.html",
            {
                "folder": folder,
                "files": files or [],
                "ticked": (files or []) if ticked is None else ticked,
                "field": {
                    "source": "/archive/folders",
                    "label": f"Save {it} in this IceDepot folder",
                    "box": f"Put {it} in {'their' if several else 'its'} own subfolder",
                    "no_name": folder_field.NO_NAME,
                    "typed": kept.into.typed,
                    "keep": kept.into.keep_name,
                    "name": name or "",
                    "line": folder_field.line(folders_there(), kept.into, name),
                    # What is filled in for this folder does not follow to another one dropped here.
                    "filled": filled_in(last) if kept.into == before else "",
                },
                "more": kept.more,
                "previews": kept.previews,
                "photo_sizes": tuple(media.PHOTO_PREVIEW_SIZES),
                "clip_lengths": tuple(media.CLIP_LENGTHS),
                "leave_out": rules_in_words(),
                "error": error,
                "pick_label": pick_label,
                "pick_files_label": pick_files_label,
                "can_drop": can_drop,
                **the_list(),
                "recent": [] if folder else recent_folders(batches),
                "step": 1,
            },
            code,
        )

    def form_for(request: Request, paths: list[Path], kept: Kept) -> Response:
        """The form with the folder or files of ``paths``, or with the reason they are refused,
        and with what was ``kept`` of the form before."""
        try:
            target = scanner.choose(paths)
        except scanner.ScanError as error:
            return form_page(request, "", kept, str(error), 400)
        chosen = {"folder": str(target.folder), "file": target.names or (), **kept.address}
        query = urlencode(chosen, doseq=True)
        if len(query) > MAX_CHOSEN_URL:
            return form_page(request, str(target.folder), kept, TOO_MANY_FILES, 400)
        return to("/archive?" + query)

    @app.get("/archive", response_class=HTMLResponse)
    def archive_page(request: Request, folder: str = "") -> Response:
        kept = Kept.from_address(request.query_params)
        files = request.query_params.getlist("file")
        return form_page(request, folder, kept, files=files)

    @app.get("/archive/folders")
    def folders(typed: str = "", keep: str = "1", folder: str = "", files: str = "") -> Response:
        """What the field for a folder of the archive suggests and says, for its script."""
        choice = destination.Choice(typed[: folder_field.MAX_TYPED], keep == "1")
        name = name_of(folder, files == "1")
        found = folder_field.answer(folders_there(), choice, name)
        _, last = archived_before(open_catalog, folder) if name else ([], "")
        if last:  # for a folder typed in the form: chosen ones come with it filled in
            before = destination.choice_for(last, name or "")
            found["before"] = {
                "typed": before.typed,
                "keep": before.keep_name,
                "text": filled_in(last),
            }
        return JSONResponse(found)

    @app.get("/archive/list", response_class=HTMLResponse)
    def list_part(request: Request, mark: str = "") -> Response:
        """The list, for a page that shows ``mark``. Nothing when nothing changed."""
        found = the_list()
        if found["mark"] == mark:
            return HTMLResponse("", headers={"HX-Reswap": "none"})
        return render(request, "_reviews.html", {**found, "live": True})

    @app.get("/archive/browse", response_class=HTMLResponse)
    def browse_page(request: Request, path: str = "") -> HTMLResponse:
        here = Path(os.path.expanduser(path)) if path else Path.home()
        here = Path(os.path.abspath(here))
        names, files, error = browse(here)
        parent = here.parent if here.parent != here else None
        drives: list[str] = []
        if is_windows:
            try:
                drives = windows_drives(drives_in_use())
            except (OSError, AttributeError):
                drives = []
        kept = Kept.from_address(request.query_params)
        return render(
            request,
            "browse.html",
            {
                "kept": kept.address,
                "more": kept.more,
                "here": str(here),
                "parent": str(parent) if parent is not None else "",
                "folders": [(name, str(here / name)) for name in names],
                "files": files[:MAX_LISTED_FILES],
                "files_left_out": max(0, len(files) - MAX_LISTED_FILES),
                "error": error,
                "drives": drives,
            },
        )

    @app.post("/archive/browse")
    async def browse_from_form(request: Request) -> Response:
        """The folder browser, with what the form holds in its address."""
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        kept = Kept.from_form(fields).address
        return to("/archive/browse" + ("?" + urlencode(kept) if kept else ""))

    @app.post("/archive/pick")
    async def pick(request: Request) -> Response:
        if pick_label is None or picker is None:
            return PlainTextResponse("This system has no folder dialog for IceDepot.\n", 404)
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        chosen = await run_in_threadpool(picker)
        if not chosen:
            return AS_IT_WAS
        return to("/archive?" + urlencode({"folder": chosen, **Kept.from_form(fields).address}))

    @app.post("/archive/pick-files")
    async def pick_some_files(request: Request) -> Response:
        if pick_files_label is None or files_picker is None:
            return PlainTextResponse("This system has no file dialog for IceDepot.\n", 404)
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        chosen = await run_in_threadpool(files_picker)
        if not chosen:
            return AS_IT_WAS
        return form_for(request, [Path(path) for path in chosen], Kept.from_form(fields))

    @app.post("/archive/drop")
    async def drop(request: Request) -> Response:
        """Put what was dropped on the page in the form. The page only knows names; the paths
        come from the system, and are used only when they are certainly the same things."""
        if not can_drop or drag_reader is None:
            return PlainTextResponse("IceDepot cannot find dropped folders on this system.\n", 404)
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        kept = Kept.from_form(fields)
        try:
            items = dropped.from_page(fields.get("items", ""))
            paths = await run_in_threadpool(drag_reader)
            found = await run_in_threadpool(dropped.match, items, paths)
        except dropped.DropError as error:
            return form_page(request, "", kept, str(error), 400)
        return form_for(request, found, kept)

    @app.post("/archive/plan")
    async def start_plan(request: Request) -> Response:
        lists = await form_lists(request, settings.token)
        if lists is None:
            return REFUSED
        fields = {name: values[0] for name, values in lists.items()}
        files = lists.get("file", [])
        folder = fields.get("folder", "").strip()
        kept = Kept.from_form(fields)
        try:
            chosen = previews_of_form(fields)
        except ValueError:
            wrong = "Choose one of the preview sizes offered."
            return form_page(request, folder, kept, wrong, 400, files=files)
        if not folder:
            missing = "Choose a folder or files to archive."
            return form_page(request, folder, kept, missing, 400, files=files)
        offered = lists.get("offered", [])
        if offered and not files:  # every box unticked: never the whole folder instead
            return form_page(request, folder, kept, NO_FILE_TICKED, 400, offered, ticked=[])
        path = _full(folder)
        try:
            target = scanner.choose([path / name for name in files] or [path])
            with scanner.refusals_said(path):
                if target.names is None and (files or not path.is_dir()):
                    absent = path / files[0] if files else path
                    raise scanner.ScanError(f"{absent} is not a folder or a file on this computer.")
        except scanner.ScanError as error:
            return form_page(request, folder, kept, str(error), 400, files=files)
        choice = kept.into
        try:
            into: str | None = destination.whole(
                choice.typed, target.folder, keep_name=choice.keep_name
            )
        except destination.PlanError:
            named = destination.preview({}, choice, target.folder.name)
            return form_page(request, folder, kept, named.problem, 400, files=files)
        # The folder's own name is what no choice means: the same request, not a second one.
        with suppress(destination.PlanError):
            if into == destination.own_name(target.folder):
                into = None
        await run_in_threadpool(runner.plan, target.folder, into, chosen, target.names)
        return to("/archive")

    def live_mark(review: Review, state: archive_job.State) -> str:
        """What the run page is at: when it changes, the whole page is asked for again."""
        if state.running:
            return "checking" if state.checking_again else state.phase.value
        return "next" if review.agreed else state.phase.value

    def page_mark(review: Review, state: archive_job.State) -> str:
        """What the whole run page is about: when it changes, its body is out of date."""
        return f"{live_mark(review, state)}.{state.shown}"

    def is_live(review: Review, state: archive_job.State) -> bool:
        return state.running or review.agreed or state.phase is archive_job.Phase.WAITING

    def run_context(review: Review, state: archive_job.State) -> dict[str, object]:
        return {
            "s": state,
            "review": review,
            "Phase": archive_job.Phase,
            "live_mark": live_mark(review, state),
            "step": step_of(state),
            "run_percent": progress(state) or 0,
            "time_left": time_left(state.seconds_left),
            "waits": runner.paused_by if review.agreed else "",
        }

    @app.get("/archive/run", response_class=HTMLResponse)
    def run_page(request: Request, id: str = "", speed: str = "", shown: str = "") -> Response:
        review = asked(id)
        if review is None:
            return to("/archive")
        state = review.job.view()
        # Looked at again each time the page opens: files change after an upload.
        safe_now, not_checked, synced = (
            (None, "", True) if state.running else report_now(review, up_to_date)
        )
        bucket = safe_now.bucket if safe_now is not None else None
        return render(
            request,
            "archive_run.html",
            {
                "rep": safe_now,
                "not_checked": not_checked,
                "old_catalog": "" if synced else sync.staleness_line(bucket, when=human.when),
                **run_context(review, state),
                "refresh": REFRESH_SECONDS if is_live(review, state) else None,
                "page_mark": page_mark(review, state),
                "bar": bar(runner.reviews(), review.id, runner.uploading),
                "not_saved": not_saved(review, state),
                "speed_refused": speed == "invalid",
                "speed_range": pacing.RANGE_TEXT,
                "show_label": SHOW_LABELS.get(system),
                "show_failed": shown == "no",
                "composition": composition(state.plan) if state.plan is not None else [],
                **details(state, safe_now),
            },
        )

    @app.get("/archive/run/live", response_class=HTMLResponse)
    def live_part(request: Request, id: str = "", phase: str = "") -> Response:
        """The part of the run page that moves. When the run reached another phase, the whole
        page is asked for again instead."""
        review = asked(id)
        state = review.job.view() if review is not None else None
        if (
            review is None
            or state is None
            or not is_live(review, state)
            or live_mark(review, state) != phase
        ):
            return Response(headers={"HX-Refresh": "true"})
        return render(request, "_run_live.html", {**run_context(review, state), "live": True})

    @app.get("/archive/run/list", response_class=HTMLResponse)
    def bar_part(request: Request, id: str = "", mark: str = "", at: str = "") -> Response:
        """The list at the top of a folder's page, for a page that shows ``mark``: only the run in
        the frame when the list did not change. The whole page is asked for again when its own
        folder is not ``at`` the same any more, so the page never contradicts its top."""
        review = asked(id)
        here = page_mark(review, review.job.view()) if review is not None else ""
        if review is None or here != at:
            return Response(headers={"HX-Refresh": "true"})
        found = bar(runner.reviews(), review.id, runner.uploading)
        if found.mark == mark:
            pill = render(request, "_run_pill.html", {"oob": True})
            pill.headers["HX-Reswap"] = "none"
            return pill
        parts = {"bar": found, "review": review, "page_mark": here, "live": True}
        return render(request, "_list_bar.html", parts)

    @app.post("/archive/show-folder")
    async def show_the_folder(request: Request) -> Response:
        """Show the archived folder in the system's file manager. The folder is the run's own:
        no path comes from the browser."""
        found = await named(request)
        if found is None:
            return REFUSED
        _, review = found
        if review is None or not reveal.available(system):
            return PlainTextResponse("There is no folder to show.\n", 404)
        shown = await run_in_threadpool(show_folder, review.job.view().folder, system)
        return page_of(review, "" if shown else "&shown=no")

    @app.post("/archive/upload")
    async def start_upload(request: Request) -> Response:
        """Upload a reviewed folder. The form names the plan its page showed: when that is not
        the plan of now, nothing is uploaded and the person is asked to look again."""
        found = await named(request)
        if found is None:
            return REFUSED
        fields, review = found
        shown = fields.get("shown", "")
        if review is None or not await run_in_threadpool(runner.upload, review.id, shown):
            return render(request, "busy.html", {"review": review}, 409)
        return to("/archive") if fields.get("from") == "list" else page_of(review)

    @app.post("/archive/go-on")
    async def go_on(request: Request) -> Response:
        """Go on with the uploads that wait since one was stopped or failed."""
        if await form_fields(request, settings.token) is None:
            return REFUSED
        await run_in_threadpool(runner.go_on)
        return to("/archive")

    @app.post("/archive/again")
    async def again(request: Request) -> Response:
        """Go on reading a folder that was stopped, or that could not be read."""
        found = await named(request)
        if found is None:
            return REFUSED
        fields, review = found
        if review is not None:
            await run_in_threadpool(runner.again, review.id)
        return to("/archive") if fields.get("from") == "list" else page_of(review)

    @app.post("/archive/stop")
    async def stop(request: Request) -> Response:
        found = await named(request)
        if found is None:
            return REFUSED
        _, review = found
        if review is not None:
            runner.stop(review.id)
        return page_of(review)

    @app.post("/archive/pause")
    async def pause(request: Request) -> Response:
        found = await named(request)
        if found is None:
            return REFUSED
        if found[1] is not None:
            runner.pause(found[1].id)
        return page_of(found[1])

    @app.post("/archive/resume")
    async def resume(request: Request) -> Response:
        found = await named(request)
        if found is None:
            return REFUSED
        if found[1] is not None:
            runner.resume(found[1].id)
        return page_of(found[1])

    @app.post("/archive/speed")
    async def speed(request: Request) -> Response:
        found = await named(request)
        if found is None:
            return REFUSED
        fields, review = found
        refused = runner.set_speed_limit(fields.get("speed_limit", ""))
        return page_of(review, "&speed=invalid" if refused and review is not None else "")

    @app.post("/archive/remove")
    async def remove(request: Request) -> Response:
        """Take a folder off the list. Its files, here and in the archive, are not touched."""
        found = await named(request)
        if found is None:
            return REFUSED
        _, review = found
        if review is not None and not await run_in_threadpool(runner.remove, review.id):
            return render(request, "busy.html", {"review": review, "uploading": True}, 409)
        return to("/archive")

    @app.get("/archive/note")
    def note(id: str = "") -> Response:
        review = asked(id)
        result, problem, synced = (
            report_now(review, up_to_date) if review is not None else (None, "", True)
        )
        if result is None:
            return PlainTextResponse(f"{problem or 'No safe-to-delete report yet.'}\n", 404)
        old = "" if synced else sync.staleness_line(result.bucket)
        return Response(
            report.note_text(result, version("icedepot"), old_catalog=old),
            media_type="text/plain; charset=utf-8",
            headers={"content-disposition": f'attachment; filename="{NOTE_NAME}"'},
        )
