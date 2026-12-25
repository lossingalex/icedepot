# SPDX-License-Identifier: Apache-2.0
"""The list of folders under review, as the archive page shows it (specs/archive-reviews)."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from icedepot.core import archive_job, cost, plan
from icedepot.web import human
from icedepot.web.runner import Review, not_saved

Phase = archive_job.Phase


@dataclass(frozen=True)
class Row:
    """One folder of the list. ``kind`` is the color of its state word. ``upload`` and ``again``
    are the labels of its buttons, "" for none."""

    id: int
    name: str
    folder: str
    kind: str
    state: str
    text: str
    shown: str = ""
    upload: str = ""
    again: str = ""
    percent: int | None = None  # how far it is, by size; None when nothing is counted
    removable: bool = True
    chosen: int = 0  # how many files were chosen, 0 for the whole folder
    not_saved: str = ""


WORKING = {"Uploading", "Paused", "Finishing"}


def percent(part: float, whole: float) -> int:
    """Whole percent, rounded down, so 100 only shows when all is done."""
    return min(100, int(100 * part / whole)) if whole > 0 else 0


def progress(state: archive_job.State) -> int | None:
    """How far the reading or the upload is, in percent. None when nothing is counted."""
    if state.checking_again:
        return None
    if state.phase is Phase.HASHING:
        return percent(state.hashed_bytes, state.to_hash_bytes)
    if state.phase is Phase.UPLOADING:
        if state.to_do_bytes:
            return percent(state.sent_bytes, state.to_do_bytes)
        return percent(state.done, state.to_do)
    return None


def files_text(count: int) -> str:
    return "1 file" if count == 1 else f"{count:,} files"


def left_out_text(state: archive_job.State, count: int) -> str:
    """``count`` files, some of them folders that could not be opened."""
    if not state.folders_left_out:
        return files_text(count)
    return "1 file or folder" if count == 1 else f"{count:,} files or folders"


def by_rules_text(state: archive_job.State) -> str:
    """The files the person's rules leave out, as the end of a text. "" when there are none."""
    count = len(state.scan.ruled_out) if state.scan is not None else 0
    return f" {files_text(count)} left out by your rules." if count else ""


def _planned(state: archive_job.State) -> tuple[str, str]:
    """(what the review found, the label of the button that archives it)"""
    if state.plan is None:  # never in this phase
        return "", ""
    new = state.plan.count(plan.Action.UPLOAD)
    read = len(state.plan.entries)
    unread = len(state.left_out)
    total = read - state.plan.count(plan.Action.KEY_TOO_LONG) + unread
    missing = f" {left_out_text(state, unread)} could not be read or used." if unread else ""
    missing += by_rules_text(state)
    if not new:
        label = "Record the duplicates" if state.needs_work else "Make the report"
        return f"{files_text(total)}, nothing new to upload.{missing}", label
    text = f"{files_text(new)} to upload, {archive_job.format_size(state.to_do_bytes)}"
    if total > new:
        text += f", of {files_text(total)}"
    estimate = state.estimate.estimate
    if estimate is None:
        return f"{text}.{missing}", "Archive"
    text += f". Storage: {cost.format_money(estimate.per_month)} a month.{missing}"
    return text, f"Archive for {cost.format_money(estimate.upload)}"


def collection_of(review: Review) -> str:
    """The collection the files of ``review`` go to: its name, or else the folder's."""
    given = review.job.view().collection or review.request.collection
    return given or review.request.folder.name


def row(review: Review, uploading: bool = False) -> Row:
    """``uploading``: its upload has begun, be it only with the checks before it."""
    state = review.job.view()
    name = collection_of(review)
    phase = state.phase

    def made(kind: str, word: str, text: str = "", **more: object) -> Row:
        folder = str(review.request.folder)
        given = {
            "chosen": len(review.request.names or ()),
            "not_saved": not_saved(review, state),
            "removable": not uploading,
            "percent": progress(state),
            **more,
        }
        return Row(review.id, name or folder, folder, kind, word, text, state.shown, **given)  # type: ignore[arg-type]

    if state.checking_again and state.running:
        return made("restoring", "Checking", "Looking for changes since the review")
    if phase is Phase.WAITING:
        return made("", "Waiting", "Waits for its turn to be read")
    if phase is Phase.SCANNING:
        return made("restoring", "Reading", "Listing the files")
    if phase is Phase.HASHING:
        text = f"{state.hashed:,} of {files_text(state.to_hash)}"
        return made("restoring", "Reading", text)
    if phase in (Phase.UPLOADING, Phase.FINISHING):
        word = "Paused" if state.paused else "Uploading"
        text = f"{state.done:,} of {files_text(state.to_do)}"
        if phase is Phase.FINISHING:
            word, text = "Finishing", "Making the report"
        return made("restoring", word, text)
    if review.agreed and uploading:
        return made("restoring", "Checking", "Asking AWS who is signed in")
    if review.agreed:
        return made("restoring", "Next", "Waits for its turn to upload")
    if phase is Phase.PLANNED and state.nothing_read:
        text = f"{left_out_text(state, len(state.left_out))}, and none could be read"
        return made("failed", "Not read", text, again="Try again")
    if phase is Phase.PLANNED:
        text, label = _planned(state)
        if state.changed:
            return made("restoring", "Changed", f"{state.changed} {text}", upload=label)
        return made("archived", "Reviewed", text, upload=label)
    if phase is Phase.DONE and state.not_archived:
        text = f"{left_out_text(state, state.not_archived)} not archived, left in place"
        if rules := by_rules_text(state):
            text += f".{rules}"
        some = (state.result and state.result.archived) or (state.report and state.report.safe)
        word = "Not all archived" if some else "Not archived"
        return made("failed", word, text, again="Try again")
    if phase is Phase.DONE:
        # What was safe to delete then may not be now: the page of the folder looks again.
        safe = state.report is not None and state.report.safe
        text = "Open it to see what is safe to delete here" if safe else "Open it for the details"
        if state.report is not None:
            at = human.moment(state.report.checked)
            text = f"{at[:1].upper()}{at[1:]}. {text}"
        if rules := by_rules_text(state):
            text = f"{rules.strip()} {text}"
            if state.plan is not None and not state.plan.entries:
                return made("", "Nothing archived", text)
        return made("archived", "Finished", text)
    if phase is Phase.STOPPED:
        return made("", "Stopped", "What was done is kept", again="Go on")
    if state.can_upload:
        return made("failed", "Not uploaded", state.error, upload="Try again")
    return made("failed", "Not read", state.error, again="Try again")


def moving(rows: list[Row]) -> bool:
    """Whether a row can change by itself, so the page has to ask again."""
    return any(one.state in {"Waiting", "Reading", "Checking", "Next"} | WORKING for one in rows)


def fingerprint(shown: object) -> str:
    """A short text that changes with what a page shows, so a page only gets what is new."""
    return hashlib.sha256(repr(shown).encode("utf-8", "surrogatepass")).hexdigest()[:16]


def told_apart(rows: list[Row]) -> dict[int, str]:
    """What tells folders with the same name apart, by their number: the shortest end of the path
    that no other one has, or how many files were chosen."""
    found = {}
    parts = {one.id: Path(one.folder).parts[::-1] for one in rows}
    for one in rows:
        here = parts[one.id]
        twins = [parts[other.id] for other in rows if other.name == one.name and other is not one]
        if not twins:
            continue
        ends = range(1, len(here) + 1)
        end = next((n for n in ends if all(twin[:n] != here[:n] for twin in twins)), 0)
        if end > 1:
            found[one.id] = f"in {Path(*reversed(here[1:end]))}"
        elif end:
            found[one.id] = here[0]
        else:
            found[one.id] = f"{files_text(one.chosen)} chosen" if one.chosen else "the whole folder"
    return found


TABS = 4  # folders shown at the top of a folder's page


@dataclass(frozen=True)
class Bar:
    """The top of a folder's page: the list the folder is in. ``rows`` are the folder and its
    neighbors in the list, ``apart`` what tells those of the same name apart. ``summary``
    follows the number of folders: how many are in each state."""

    total: int
    summary: str
    rows: list[Row]
    apart: dict[int, str]
    moving: bool
    mark: str


def bar(reviews: list[Review], here: int, uploading: Callable[[int], bool]) -> Bar:
    """The top of the page of the folder ``here``."""
    rows = [row(review, uploading(review.id)) for review in reviews]
    counts = Counter("next to upload" if one.state == "Next" else one.state.lower() for one in rows)
    if len(counts) == 1:
        summary = f", all {next(iter(counts))}"
    else:
        summary = ": " + ", ".join(f"{count:,} {word}" for word, count in counts.items())
    at = next((place for place, one in enumerate(rows) if one.id == here), 0)
    first = max(0, min(at - 1, len(rows) - TABS))
    near = rows[first : first + TABS]
    apart = told_apart(rows)
    seen = [(one.id, one.name, one.state, one.percent) for one in near]
    return Bar(len(rows), summary, near, apart, moving(rows), fingerprint((summary, seen, apart)))
