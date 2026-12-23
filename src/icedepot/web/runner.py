# SPDX-License-Identifier: Apache-2.0
"""The archive work of this server: the folders under review, and what they upload
(specs/archive-reviews, specs/archive-page).

Two workers at most, each in its own thread:

* **Reading.** Folders are read one after the other, in the order they were added. Reading only
  reads: local files, and the catalog.
* **Writing.** Uploads, one after the other, and other work on the catalog (a sync, an audit):
  only one of them at any time, so the bucket's lock and the catalog are never shared.

The reviews are saved on this computer (``core.reviews``), so they are still there after a
restart. What the person agreed to upload is not: after a restart they are asked again.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from icedepot.core import archive_job, auth, awake, media, pacing, status
from icedepot.core import reviews as saved

OverviewProvider = Callable[[], status.Overview]
Start = Callable[[Callable[[], None]], None]
JobFactory = Callable[[Path, str | None], archive_job.ArchiveJob]
OpenStore = Callable[[], saved.Store]

log = logging.getLogger(__name__)

Phase = archive_job.Phase
UNEXPECTED = (
    "IceDepot stopped on an unexpected error. The details are in the terminal window where "
    "IceDepot runs. Archiving the folder again carries on where it stopped."
)
NOT_SAVED = (
    "This review could not be saved on this computer, so it is gone when IceDepot stops. The "
    "details are in the terminal window where IceDepot runs."
)
NOT_SAVED_WHOLE = (
    "Some of what was read could not be saved on this computer, so IceDepot reads those files "
    "again after a restart. The details are in the terminal window where IceDepot runs."
)
NOT_BROUGHT_BACK = (
    "This IceDepot does not understand some saved reviews, so they left the list. Their files "
    "were not touched. Add the folders again:"
)
NOT_READ = (
    "The reviews saved on this computer could not be read. The details are in the terminal "
    "window where IceDepot runs."
)


def not_saved(review: Review, state: archive_job.State) -> str:
    """What the pages say about a review that a restart would lose, or ""."""
    if review.saved_id is None:
        return NOT_SAVED
    return NOT_SAVED_WHOLE if state.unsaved else ""


def _same_disk(one: Path, other: Path) -> bool:
    try:
        return os.stat(one).st_dev == os.stat(other).st_dev
    except OSError:
        return True


def start_thread(work: Callable[[], None]) -> None:
    """Run ``work`` in a daemon thread.

    ``icedepot serve`` asks a run to stop and waits for it before it exits, so the run writes
    its records and releases the bucket lock; a daemon thread never keeps the program alive
    after a second Ctrl+C.
    """
    threading.Thread(target=work, name="icedepot-archive", daemon=True).start()


@dataclass(frozen=True)
class Review:
    """One folder of the list. ``saved_id`` is its number in the saved reviews (None: it could
    not be saved). ``agreed`` is set while the person wants it uploaded."""

    id: int
    request: saved.Request
    job: archive_job.ArchiveJob
    saved_id: int | None = None
    agreed: bool = False


class ArchiveRunner:
    def __init__(
        self,
        provider: OverviewProvider,
        start: Start = start_thread,
        new_job: JobFactory = archive_job.ArchiveJob,
        open_store: OpenStore = saved.open_store,
    ) -> None:
        self._provider = provider
        self._told: Callable[[status.Overview], None] = lambda _: None
        self._start = start
        self._new_job = new_job
        self._open_store = open_store
        self._guard = threading.RLock()
        self._idle = threading.Condition(self._guard)
        self._reviews: dict[int, Review] = {}  # in the order they were added
        self._number = 0
        self._to_read: list[int] = []
        self._to_upload: list[int] = []
        self._reading: int | None = None
        self._uploading: int | None = None
        self._reader = False  # a reading thread is at work
        self._writer = False  # an upload, a sync or an audit is at work
        self._closed = False
        self._stopping: set[int] = set()  # stopped by the person, not with the server
        self._limit: float | None = None
        self.paused_by = ""  # why the uploads still to come wait for the person
        self._paused_on: int | None = None  # the upload they wait for
        self.problem = ""  # what is wrong with the saved reviews

    def tell(self, told: Callable[[status.Overview], None]) -> None:
        """What to call with each answer of AWS a review or an upload gets, so the menu of every
        page says the same as they do."""
        self._told = told

    def _overview(self) -> status.Overview:
        found = self._provider()
        self._told(found)
        return found

    # What the pages show.

    def reviews(self) -> list[Review]:
        with self._guard:
            return list(self._reviews.values())

    def find(self, number: int | None) -> Review | None:
        with self._guard:
            return self._reviews.get(number) if number is not None else None

    @property
    def current(self) -> Review | None:
        """The folder being uploaded, or read, or else the last one added."""
        with self._guard:
            for number in (self._uploading, self._reading):
                if number is not None and number in self._reviews:
                    return self._reviews[number]
            return next(reversed(self._reviews.values()), None)

    @property
    def job(self) -> archive_job.ArchiveJob | None:
        found = self.current
        return found.job if found is not None else None

    @property
    def busy(self) -> bool:
        """Whether anything is being read, uploaded, synced or audited."""
        with self._guard:
            return self._reader or self._writer

    @property
    def writing(self) -> bool:
        with self._guard:
            return self._writer

    def working_on(self, number: int) -> bool:
        with self._guard:
            return number in (self._reading, self._uploading)

    # The saved reviews. A problem with them never stops the work.

    def _save(self, work: Callable[[saved.Store], None]) -> bool:
        try:
            with self._open_store() as store:
                work(store)
        except saved.ReviewError as error:
            log.warning("Reviews: %s", error)
            return False
        return True

    def load(self) -> None:
        """Bring back the reviews saved by an earlier run of IceDepot, and go on with them."""

        def bring_back(store: saved.Store) -> None:
            lost = store.drop_damaged()
            if lost:
                self.problem = f"{NOT_BROUGHT_BACK} {', '.join(lost)}"
            stopped = store.stopped()
            for saved_id, request in store.reviews().items():
                self._new(request, saved_id, saved_id in stopped)

        if not self._save(bring_back):
            self.problem = NOT_READ
        self._read_next()

    # Adding and removing.

    def _job(self, request: saved.Request, saved_id: int | None) -> archive_job.ArchiveJob:
        job = self._new_job(request.folder, request.collection)
        job.previews = request.previews
        job.names = request.names
        if self._limit is not None:
            job.set_speed_limit(self._limit)
        if saved_id is not None:
            job.keep = lambda items: self._save(lambda store: store.keep(saved_id, items))
        job.others_download = lambda folder: self._others_download(job, folder)
        job.wait()
        return job

    def _others_download(self, job: archive_job.ArchiveJob, folder: Path) -> int:
        """What the other folder at work still downloads to the disk of ``folder``."""
        with self._guard:
            at_work = {self._reading, self._uploading} - {None}
            others = [one for one in self._reviews.values() if one.id in at_work]
        return sum(
            one.job.to_download()
            for one in others
            if one.job is not job and _same_disk(one.request.folder, folder)
        )

    def _new(self, request: saved.Request, saved_id: int | None, stopped: bool = False) -> Review:
        with self._guard:
            self._number += 1
            review = Review(self._number, request, self._job(request, saved_id), saved_id)
            self._reviews[review.id] = review
            if stopped:
                review.job.wait(stopped=True)
            else:
                self._to_read.append(review.id)
            return review

    def plan(
        self,
        folder: Path,
        collection: str | None,
        previews: media.Previews = media.ALL_PREVIEWS,
        names: tuple[str, ...] | None = None,
    ) -> int:
        """Add ``folder``, or its files ``names``, to the list and read it in the background.
        Returns its number. The same request in the list is looked at again, not added twice."""
        request = saved.Request(folder, collection, names, previews)
        with self._guard:  # also while it is saved: a second press must find the first
            same = next((one for one in self._reviews.values() if one.request == request), None)
            if same is not None and same.job.view().phase is not Phase.DONE:
                self.again(same.id)  # looks at the folder again, unless it is being worked on
                return same.id
            if same is not None:
                self.remove(same.id)
            numbers: list[int] = []
            self._save(lambda store: numbers.append(store.add(request)))
            review = self._new(request, numbers[0] if numbers else None)
        self._read_next()
        return review.id

    def again(self, number: int) -> bool:
        """Look at a folder again: one that was stopped, failed, was not archived whole, or
        waits for an answer. Files already read are not read again unless they changed."""
        with self._guard:
            review = self._reviews.get(number)
            if review is None or review.agreed or self.working_on(number):
                return False
            state = review.job.view()
            looked_at = state.phase in (Phase.STOPPED, Phase.FAILED, Phase.PLANNED)
            if not looked_at and not (state.phase is Phase.DONE and state.not_archived):
                return False
            job = self._job(review.request, review.saved_id)
            job.known = review.job.read_so_far()
            self._reviews[number] = replace(review, job=job)
            self._to_read.append(number)
        self._mark_stopped(review, False)
        self._read_next()
        return True

    def _mark_stopped(self, review: Review, stopped: bool) -> None:
        """Save whether the person stopped it: then it does not go on after a restart."""
        saved_id = review.saved_id
        if saved_id is not None:
            self._save(lambda store: store.set_stopped(saved_id, stopped))

    def _note_stop(self, review: Review) -> None:
        with self._guard:
            asked = review.id in self._stopping
            self._stopping.discard(review.id)
        if asked and review.job.view().phase is Phase.STOPPED:
            self._mark_stopped(review, True)

    def remove(self, number: int) -> bool:
        """Take a folder off the list. False while it is uploaded. Its files, here and in the
        archive, are not touched."""
        with self._guard:
            review = self._reviews.get(number)
            if review is None:
                return True
            if self._uploading == number:
                return False
            del self._reviews[number]
            for waiting in (self._to_read, self._to_upload):
                if number in waiting:
                    waiting.remove(number)
            self._settle_pause()
        review.job.stop()
        self._forget(review)
        return True

    def _forget(self, review: Review) -> None:
        saved_id = review.saved_id
        if saved_id is not None:
            self._save(lambda store: store.remove(saved_id))

    # Reading.

    def _read_next(self) -> None:
        with self._guard:
            if self._reader or self._closed or not self._to_read:
                return
            self._reader = True
        self._start(self._read_all)

    def _read_all(self) -> None:
        # One block for all folders: a computer left alone could sleep between two of them.
        with awake.keep_awake():
            self._read_each()

    def _read_each(self) -> None:
        while True:
            with self._guard:
                self._reading = None
                if not self._to_read or self._closed:
                    self._reader = False
                    self._idle.notify_all()
                    return
                number = self._to_read.pop(0)
                self._reading = number
                review = self._reviews[number]
            self._guarded(review.job, lambda review=review: self._read(review))  # type: ignore[misc]
            self._note_stop(review)

    def _read(self, review: Review) -> None:
        saved_id = review.saved_id
        if saved_id is not None:

            def bring_back(store: saved.Store) -> None:
                review.job.known = {**store.known(saved_id), **review.job.known}

            self._save(bring_back)
        review.job.prepare(self._overview, alone=self._alone)

    @staticmethod
    def _guarded(job: archive_job.ArchiveJob, work: Callable[[], None]) -> None:
        try:
            work()
        except Exception:  # never leave a run looking alive
            # The page gets a fixed text; the error and its traceback go to the log only.
            log.exception("Archive run stopped on an unexpected error")
            job.fail(UNEXPECTED)

    # Writing: uploads, one after the other, and other work on the catalog.

    def _claim(self) -> bool:
        with self._guard:
            if self._writer or self._closed:
                return False
            self._writer = True
            return True

    def _free(self) -> None:
        with self._guard:
            self._writer = False
            self._idle.notify_all()
        self._upload_next()

    def _alone(self, work: Callable[[], None]) -> bool:
        """Run ``work`` here and now unless other work is writing. Whether it ran."""
        if not self._claim():
            return False
        try:
            work()
        finally:
            self._free()
        return True

    def run_other(self, work: Callable[[], None]) -> bool:
        """Run other work on the catalog (a catalog sync, an audit), so it never overlaps an
        upload. False when one is under way. ``work`` must not raise."""
        if not self._claim():
            return False

        def guarded() -> None:
            with awake.keep_awake():  # an upload may wait for it
                try:
                    work()
                finally:
                    self._free()

        self._start(guarded)
        return True

    def upload(self, number: int, shown: str) -> bool:
        """Upload a reviewed folder, after those already waiting. ``shown`` is the plan the
        person saw: False when it is not the plan of now, or there is nothing to upload."""
        with self._guard:
            review = self._reviews.get(number)
            if review is None:
                return False
            if review.agreed:
                return True
            state = review.job.view()
            if not state.can_upload or state.shown != shown:
                return False
            review.job.go()
            self._reviews[number] = replace(review, agreed=True)
            # The one the others wait for comes before them again.
            first = number == self._paused_on and bool(self.paused_by)
            self._to_upload.insert(0 if first else len(self._to_upload), number)
            if number == self._paused_on or self._to_upload == [number]:
                self.paused_by = ""
        self._upload_next()
        return True

    def go_on(self) -> None:
        """Go on with the uploads that wait since one was stopped or failed."""
        with self._guard:
            self.paused_by = ""
        self._upload_next()

    def _settle_pause(self) -> None:
        if not self._to_upload:
            self.paused_by = ""

    def _upload_next(self) -> None:
        with self._guard:
            if not self._to_upload or self.paused_by or not self._claim():
                return
        self._start(self._upload_all)

    def _upload_all(self) -> None:
        with awake.keep_awake():  # also during the checks between two folders
            self._upload_each()
            self._free()

    def _upload_each(self) -> None:
        while True:
            with self._guard:
                self._uploading = None
                if not self._to_upload or self.paused_by or self._closed:
                    return
                number = self._to_upload.pop(0)
                self._uploading = number
                review = self._reviews[number]
            alone: list[bool] = []
            self._guarded(
                review.job,
                lambda job=review.job, alone=alone: self._upload(job, alone),  # type: ignore[misc]
            )
            self._ended(review, others_wait=not alone)

    def _upload(self, job: archive_job.ArchiveJob, alone: list[bool]) -> None:
        """Check the folder again, then upload it. ``alone`` is filled when what went wrong is
        about this folder only."""
        overview = self._overview()
        # Without a sign-in there is no archive to compare with: the upload says what is wrong.
        if overview.connection.state is auth.SignIn.READY and not job.check_again(lambda: overview):
            alone.append(True)
            return
        job.upload(lambda: overview, fresh=False)

    def _ended(self, review: Review, others_wait: bool) -> None:
        self._note_stop(review)
        state = review.job.view()
        phase = state.phase
        # Not one file went up: the next folders would most likely end the same way.
        result = state.result
        nothing = result is not None and bool(result.failures) and not result.archived
        failed = phase is Phase.FAILED or (phase is Phase.DONE and nothing)
        with self._guard:
            self._reviews[review.id] = replace(review, agreed=False)
            stopped = phase is Phase.STOPPED or (failed and others_wait)
            if stopped and self._to_upload:
                name = review.request.folder.name or str(review.request.folder)
                how = "was stopped" if phase is Phase.STOPPED else "failed"
                self.paused_by = f"The upload of {name} {how}, so the next ones wait."
                self._paused_on = review.id
        if phase is Phase.DONE and not state.not_archived:
            self._forget(review)

    # Steering.

    def stop(self, number: int | None = None) -> None:
        """Stop reading or uploading one folder, or all work for good when none is given. A
        folder that waits for its turn to upload goes back to its review."""
        with self._guard:
            if number is None:
                self._closed = True
            elif number in self._to_upload:
                self._to_upload.remove(number)
                self._reviews[number] = replace(self._reviews[number], agreed=False)
                self._settle_pause()
            if number in (self._reading, self._uploading) and number is not None:
                self._stopping.add(number)
            active = [
                self._reviews[one].job
                for one in (self._reading, self._uploading)
                if one in self._reviews and number in (None, one)
            ]
        for job in active:
            job.stop()

    def uploading(self, number: int) -> bool:
        with self._guard:
            return self._uploading == number

    @property
    def at_upload(self) -> bool:
        """Whether a folder is being uploaded, not only the catalog synced or audited."""
        with self._guard:
            return self._uploading is not None

    def give_lock_back(self) -> None:
        """When the program ends in the middle of an upload."""
        with self._guard:
            review = self._reviews.get(self._uploading) if self._uploading is not None else None
        if review is not None:
            review.job.give_lock_back()

    def pause(self, number: int) -> None:
        """Pause the upload of a folder. Nothing when it is not uploaded now."""
        review = self.find(number)
        if review is not None:
            review.job.pause()

    def resume(self, number: int) -> None:
        review = self.find(number)
        if review is not None:
            review.job.resume()

    def set_speed_limit(self, text: str) -> str:
        """Set the speed limit of every upload, from a form. Returns why it was refused."""
        try:
            limit = pacing.parse_mbit(text)
            for review in self.reviews():
                review.job.set_speed_limit(limit)
        except ValueError as error:
            return f"{error} The limit was not changed."
        self._limit = limit
        return ""

    def wait(self, timeout: float | None = None) -> bool:
        """Wait until no work is under way, at most ``timeout`` seconds. True when none is."""
        until = None if timeout is None else time.monotonic() + timeout
        with self._idle:
            while self._reader or self._writer:
                left = None if until is None else until - time.monotonic()
                if left is not None and left <= 0:
                    return False
                self._idle.wait(left)
            return True
