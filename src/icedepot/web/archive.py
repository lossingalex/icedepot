# SPDX-License-Identifier: Apache-2.0
"""The archive pages: pick a folder or files, see the plan and its cost, confirm, upload, read
the report.

specs/archive-page. The work itself is ``core.archive_job``; this module only starts it in a
worker thread, one run at a time, and renders its state. Pages refresh themselves while work
runs, so no script is needed. Local files are only read: the folder browser lists folder
and file names, and the note is sent to the browser to save, never written by IceDepot.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot import setup_guide
from icedepot.core import archive, archive_job, media, pacing, plan, report, scanner, status
from icedepot.core.processes import NO_WINDOW
from icedepot.web.security import CSRF_FIELD, csrf_ok, csrf_token
from icedepot.web.settings import ServerSettings

OverviewProvider = Callable[[], status.Overview]
Start = Callable[[Callable[[], None]], None]
FolderPicker = Callable[[], str | None]
FilesPicker = Callable[[], list[str]]
JobFactory = Callable[[Path, str | None], archive_job.ArchiveJob]

log = logging.getLogger(__name__)

MACOS = "darwin"
WINDOWS = "win32"
UNEXPECTED = (
    "IceDepot stopped on an unexpected error. The details are in the terminal window where "
    "IceDepot runs. Archiving the folder again carries on where it stopped."
)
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


def start_thread(work: Callable[[], None]) -> None:
    """Run ``work`` in a daemon thread.

    ``icedepot serve`` asks a run to stop and waits for it before it exits, so the run writes
    its records and releases the bucket lock; a daemon thread never keeps the program alive
    after a second Ctrl+C.
    """
    threading.Thread(target=work, name="icedepot-archive", daemon=True).start()


def _run_dialog(command: list[str], **options: str) -> str:
    """Run a system dialog. What it printed, or "" when it was cancelled or failed."""
    try:
        done = subprocess.run(  # type: ignore[call-overload]  # noqa: S603 - fixed arguments
            command,
            capture_output=True,
            text=True,
            timeout=PICK_TIMEOUT,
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


class ArchiveRunner:
    """The archive run of this server: at most one plan or upload at a time."""

    def __init__(
        self,
        overview: OverviewProvider,
        start: Start = start_thread,
        new_job: JobFactory = archive_job.ArchiveJob,
    ) -> None:
        self._overview = overview
        self._start = start
        self._new_job = new_job
        self._guard = threading.Lock()
        self._busy = False
        self._idle = threading.Event()
        self._idle.set()
        self.job: archive_job.ArchiveJob | None = None

    @property
    def busy(self) -> bool:
        with self._guard:
            return self._busy

    def _run(self, job: archive_job.ArchiveJob, work: Callable[[], None]) -> None:
        def guarded() -> None:
            try:
                work()
            except Exception:  # never leave a run looking alive
                # The page gets a fixed text; the error and its traceback go to the log only.
                log.exception("Archive run stopped on an unexpected error")
                job.fail(UNEXPECTED)
            finally:
                with self._guard:
                    self._busy = False
                    self._idle.set()

        self._start(guarded)

    def _claim(self) -> bool:
        with self._guard:
            if self._busy:
                return False
            self._busy = True
            self._idle.clear()
            return True

    def run_other(self, work: Callable[[], None]) -> bool:
        """Run other work on the catalog (a catalog sync) as this server's one run, so it never
        overlaps a plan or an upload. False when a run is under way. ``work`` must not raise."""
        if not self._claim():
            return False

        def guarded() -> None:
            try:
                work()
            finally:
                with self._guard:
                    self._busy = False
                    self._idle.set()

        self._start(guarded)
        return True

    def plan(
        self,
        folder: Path,
        collection: str | None,
        previews: media.Previews = media.ALL_PREVIEWS,
        names: tuple[str, ...] | None = None,
    ) -> bool:
        """Start a plan of ``folder``, or of its files ``names``. False when a run is under way."""
        if not self._claim():
            return False
        job = self._new_job(folder, collection)
        job.previews = previews
        job.names = names
        self.job = job
        self._run(job, lambda: job.prepare(self._overview))
        return True

    def upload(self) -> bool:
        """Start the upload of the current plan. False when there is none or a run is on."""
        job = self.job
        if job is None or not job.view().can_upload:
            return False
        if not self._claim():
            return False
        self._run(job, lambda: job.upload(self._overview))
        return True

    def stop(self) -> None:
        if self.job is not None and self.busy:
            self.job.stop()

    def pause(self) -> None:
        if self.job is not None and self.busy:
            self.job.pause()

    def resume(self) -> None:
        if self.job is not None:
            self.job.resume()

    def set_speed_limit(self, text: str) -> str:
        """Set the speed limit of the current job from a form. Returns why it was refused."""
        if self.job is None:
            return ""
        try:
            self.job.set_speed_limit(pacing.parse_mbit(text))
        except ValueError as error:
            return f"{error} The limit was not changed."
        return ""

    def wait(self, timeout: float | None = None) -> bool:
        """Wait until no run is under way, at most ``timeout`` seconds. True when none is."""
        return self._idle.wait(timeout)

    def reset(self) -> bool:
        """Drop the current plan or result. False while a run is under way."""
        with self._guard:
            if self._busy:
                return False
            self.job = None
            return True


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
    except OSError as error:
        return [], [], f"This folder cannot be opened: {error.strerror or error}."
    return sorted(folders, key=str.casefold), sorted(files, key=str.casefold), ""


def details(state: archive_job.State) -> dict[str, dict[str, object]]:
    """Counts and lists the run page shows, worked out here to keep the template plain."""
    out: dict[str, dict[str, object]] = {
        "plan_counts": {},
        "plan_lists": {},
        "result_counts": {},
        "result_lists": {},
        "report_lists": {},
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
        )
    unreadable = [f"{i.rel_path}: {i.reason}" for i in listing.unreadable] if listing else []
    if hashes is not None:
        unreadable += [f"{i.rel_path}: {i.reason}" for i in hashes.unreadable]
        out["plan_lists"]["changed"] = [item.rel_path for item in hashes.changed]
    out["plan_lists"]["unreadable"] = unreadable
    result = state.result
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
            "not_archived": [
                f"{item.rel_path}: {item.outcome.value}, {item.detail}" for item in result.failures
            ]
            + state.left_out,
        }
    found = state.report
    if found is not None:
        out["report_lists"] = {
            "folders": [f"{folder}/" for folder in found.safe_folders],
            "loose": [item.rel_path for item in found.loose_files],
            "keep": [f"{item.rel_path}: {item.text}" for item in found.not_safe],
        }
    return out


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
    drive_mask: Callable[[], int] | None = None,
) -> None:
    csrf = csrf_token(settings.token)
    picker = pick_folder if pick_folder is not None else system_picker(system)
    files_picker = pick_files if pick_files is not None else system_files_picker(system)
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

    def form_page(
        request: Request,
        folder: str = "",
        collection: str = "",
        error: str = "",
        code: int = 200,
        previews: media.Previews = media.ALL_PREVIEWS,
        files: list[str] | None = None,
    ) -> HTMLResponse:
        return render(
            request,
            "archive.html",
            {
                "folder": folder,
                "files": files or [],
                "collection": collection,
                "previews": previews,
                "photo_sizes": tuple(media.PHOTO_PREVIEW_SIZES),
                "clip_lengths": tuple(media.CLIP_LENGTHS),
                "error": error,
                "pick_label": pick_label,
                "pick_files_label": pick_files_label,
                "last_run": runner.job is not None,
            },
            code,
        )

    @app.get("/archive", response_class=HTMLResponse)
    def archive_page(request: Request, folder: str = "") -> Response:
        if runner.busy:
            return to("/archive/run")
        return form_page(request, folder, files=request.query_params.getlist("file"))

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
        return render(
            request,
            "browse.html",
            {
                "here": str(here),
                "parent": str(parent) if parent is not None else "",
                "folders": [(name, str(here / name)) for name in names],
                "files": files[:MAX_LISTED_FILES],
                "files_left_out": max(0, len(files) - MAX_LISTED_FILES),
                "error": error,
                "drives": drives,
            },
        )

    @app.post("/archive/pick")
    async def pick(request: Request) -> Response:
        if pick_label is None or picker is None:
            return PlainTextResponse("This system has no folder dialog for IceDepot.\n", 404)
        if await form_fields(request, settings.token) is None:
            return REFUSED
        chosen = await run_in_threadpool(picker)
        if not chosen:
            return to("/archive")
        return to("/archive?" + urlencode({"folder": chosen}))

    @app.post("/archive/pick-files")
    async def pick_some_files(request: Request) -> Response:
        if pick_files_label is None or files_picker is None:
            return PlainTextResponse("This system has no file dialog for IceDepot.\n", 404)
        if await form_fields(request, settings.token) is None:
            return REFUSED
        chosen = await run_in_threadpool(files_picker)
        if not chosen:
            return to("/archive")
        try:
            target = scanner.choose([Path(path) for path in chosen])
        except scanner.ScanError as error:
            return form_page(request, error=str(error), code=400)
        query = urlencode({"folder": str(target.folder), "file": target.names or ()}, doseq=True)
        if len(query) > MAX_CHOSEN_URL:
            return form_page(request, str(target.folder), error=TOO_MANY_FILES, code=400)
        return to("/archive?" + query)

    @app.post("/archive/plan")
    async def start_plan(request: Request) -> Response:
        lists = await form_lists(request, settings.token)
        if lists is None:
            return REFUSED
        fields = {name: values[0] for name, values in lists.items()}
        files = lists.get("file", [])
        folder = fields.get("folder", "").strip()
        collection = fields.get("collection", "").strip()
        # A box left unticked is not sent at all. Sizes the form does not offer are refused.
        try:
            chosen = media.Previews(
                photos="previews" in fields,
                clips="clips" in fields,
                photo_size=int(fields.get("preview_size", "") or media.DEFAULT_PHOTO_SIZE),
                clip_seconds=int(fields.get("clip_length", "") or media.DEFAULT_CLIP_SECONDS),
            )
        except ValueError:
            return form_page(
                request,
                folder,
                collection,
                "Choose one of the preview sizes offered.",
                400,
                files=files,
            )
        if not folder:
            return form_page(
                request,
                folder,
                collection,
                "Choose a folder or files to archive.",
                400,
                chosen,
                files,
            )
        path = Path(os.path.abspath(os.path.expanduser(folder)))
        try:
            target = scanner.choose([path / name for name in files] or [path])
            if target.names is None and (files or not path.is_dir()):
                missing = path / files[0] if files else path
                raise scanner.ScanError(f"{missing} is not a folder or a file on this computer.")
        except scanner.ScanError as error:
            return form_page(request, folder, collection, str(error), 400, chosen, files)
        if not runner.plan(target.folder, collection or None, chosen, target.names):
            return render(request, "busy.html", {}, 409)
        return to("/archive/run")

    @app.get("/archive/run", response_class=HTMLResponse)
    def run_page(request: Request, speed: str = "") -> Response:
        job = runner.job
        if job is None:
            return to("/archive")
        state = job.view()
        return render(
            request,
            "archive_run.html",
            {
                "s": state,
                "Phase": archive_job.Phase,
                "refresh": REFRESH_SECONDS if state.running or runner.busy else None,
                "sign_in_steps": setup_guide.sign_in_steps(),
                "speed_refused": speed == "invalid",
                "speed_range": pacing.RANGE_TEXT,
                **details(state),
            },
        )

    @app.post("/archive/upload")
    async def start_upload(request: Request) -> Response:
        if await form_fields(request, settings.token) is None:
            return REFUSED
        if not runner.upload():
            return render(request, "busy.html", {}, 409)
        return to("/archive/run")

    @app.post("/archive/stop")
    async def stop(request: Request) -> Response:
        if await form_fields(request, settings.token) is None:
            return REFUSED
        runner.stop()
        return to("/archive/run")

    @app.post("/archive/pause")
    async def pause(request: Request) -> Response:
        if await form_fields(request, settings.token) is None:
            return REFUSED
        runner.pause()
        return to("/archive/run")

    @app.post("/archive/resume")
    async def resume(request: Request) -> Response:
        if await form_fields(request, settings.token) is None:
            return REFUSED
        runner.resume()
        return to("/archive/run")

    @app.post("/archive/speed")
    async def speed(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        refused = runner.set_speed_limit(fields.get("speed_limit", ""))
        if refused:
            return to("/archive/run?speed=invalid")
        return to("/archive/run")

    @app.post("/archive/reset")
    async def reset(request: Request) -> Response:
        if await form_fields(request, settings.token) is None:
            return REFUSED
        if not runner.reset():
            return render(request, "busy.html", {}, 409)
        return to("/archive")

    @app.get("/archive/note")
    def note() -> Response:
        job = runner.job
        result = job.view().report if job is not None else None
        if result is None:
            return PlainTextResponse("No safe-to-delete report yet.\n", 404)
        return Response(
            report.note_text(result, version("icedepot")),
            media_type="text/plain; charset=utf-8",
            headers={"content-disposition": f'attachment; filename="{NOTE_NAME}"'},
        )
