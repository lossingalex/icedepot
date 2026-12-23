# SPDX-License-Identifier: Apache-2.0
"""The list of folders under review, as the archive page shows it (specs/archive-reviews)."""

from __future__ import annotations

from dataclasses import dataclass

from icedepot.core import archive_job, cost, plan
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
    done: int = 0
    total: int = 0
    removable: bool = True
    chosen: int = 0  # how many files were chosen, 0 for the whole folder
    not_saved: str = ""


WORKING = {"Uploading", "Paused", "Finishing"}


def files_text(count: int) -> str:
    return "1 file" if count == 1 else f"{count:,} files"


def left_out_text(state: archive_job.State, count: int) -> str:
    """``count`` files, some of them folders that could not be opened."""
    if not state.folders_left_out:
        return files_text(count)
    return "1 file or folder" if count == 1 else f"{count:,} files or folders"


def _planned(state: archive_job.State) -> tuple[str, str]:
    """(what the review found, the label of the button that archives it)"""
    if state.plan is None:  # never in this phase
        return "", ""
    new = state.plan.count(plan.Action.UPLOAD)
    read = len(state.plan.entries)
    unread = len(state.left_out)
    total = read - state.plan.count(plan.Action.KEY_TOO_LONG) + unread
    missing = f" {left_out_text(state, unread)} could not be read or used." if unread else ""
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
            **more,
        }
        return Row(review.id, name or folder, folder, kind, word, text, state.shown, **given)  # type: ignore[arg-type]

    if state.checking_again and state.running:
        return made("restoring", "Checking", "Looking for changes since the review")
    if phase is Phase.WAITING:
        return made("", "Waiting", "To be read after the folders before it")
    if phase is Phase.SCANNING:
        return made("restoring", "Reading", "Listing the files")
    if phase is Phase.HASHING:
        text = f"{state.hashed:,} of {files_text(state.to_hash)}"
        return made("restoring", "Reading", text, done=state.hashed, total=state.to_hash)
    if phase in (Phase.UPLOADING, Phase.FINISHING):
        word = "Paused" if state.paused else "Uploading"
        text = f"{state.done:,} of {files_text(state.to_do)}"
        if phase is Phase.FINISHING:
            word, text = "Finishing", "Making the report"
        counts = {"done": state.done, "total": state.to_do}
        return made("restoring", word, text, **counts)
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
        some = (state.result and state.result.archived) or (state.report and state.report.safe)
        word = "Not all archived" if some else "Not archived"
        return made("failed", word, text, again="Try again")
    if phase is Phase.DONE:
        # What was safe to delete then may not be now: the page of the folder looks again.
        safe = state.report is not None and state.report.safe
        text = "Open it to see what is safe to delete here" if safe else "Open it for the details"
        return made("archived", "Archived", text)
    if phase is Phase.STOPPED:
        return made("", "Stopped", "What was done is kept", again="Go on")
    if state.can_upload:
        return made("failed", "Not uploaded", state.error, upload="Try again")
    return made("failed", "Not read", state.error, again="Try again")


def moving(rows: list[Row]) -> bool:
    """Whether a row can change by itself, so the page has to ask again."""
    return any(one.state in {"Waiting", "Reading", "Checking", "Next"} | WORKING for one in rows)
