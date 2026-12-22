# SPDX-License-Identifier: Apache-2.0
"""Chunked mode for cloud-synced folders (SPEC 4.5 and 5.5).

A folder synced by iCloud Drive or Google Drive for desktop can hold far more cloud-only
files than the disk has room for: reading a cloud-only file downloads it. Chunked mode splits
the scanned files, in scan order, into chunks that each download at most a few GB, and
archives one chunk at a time: wait until the chunk's cloud-only files fit on the disk, hash
them, plan, upload and verify, then go on to the next chunk. When the next chunk does not
fit, the run waits while the user frees space, and checks again on its own every few seconds.

This module never removes, moves or changes a local file (safety rule 2): freeing space is
the user's step, outside the app. Files the catalog already records as archived at the same
path, with the same size and modified time, are not read again, so a stopped run carries on
without downloading what is done.
"""

from __future__ import annotations

import os
import shutil
import stat
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from icedepot.core import archive, catalog, media, pacing, plan, scanner, storage

GB = 10**9
DEFAULT_CHUNK_GB = 5.0
MIN_CHUNK_GB = 1.0
MAX_CHUNK_GB = 1000.0
POLL_SECONDS = 15.0


def chunk_bytes(gigabytes: float) -> int:
    """Bytes in a chunk of ``gigabytes`` GB. Raises ValueError outside 1 to 1,000 GB."""
    if not MIN_CHUNK_GB <= gigabytes <= MAX_CHUNK_GB:
        raise ValueError(
            f"A chunk size is from {MIN_CHUNK_GB:g} to {MAX_CHUNK_GB:,.0f} GB, not {gigabytes:g}."
        )
    return int(gigabytes * GB)


@dataclass(frozen=True)
class Chunk:
    """Files archived together, in scan order. ``number`` counts from 1."""

    number: int
    files: tuple[scanner.ScannedFile, ...]

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.files)

    @property
    def cloud_only_bytes(self) -> int:
        return sum(item.size for item in self.files if item.cloud_only)

    @property
    def needed_bytes(self) -> int:
        """Free space needed before reading: the downloads plus 1 GB to spare, or 0."""
        cloud = self.cloud_only_bytes
        return cloud + scanner.FREE_SPACE_HEADROOM if cloud else 0


@dataclass(frozen=True)
class Split:
    """The files to read, in chunks, and those already archived that are not read again."""

    chunks: list[Chunk] = field(default_factory=list)
    known: list[scanner.ScannedFile] = field(default_factory=list)

    @property
    def files(self) -> int:
        return sum(len(chunk.files) for chunk in self.chunks)

    @property
    def total_bytes(self) -> int:
        return sum(chunk.total_bytes for chunk in self.chunks)

    @property
    def cloud_only_bytes(self) -> int:
        return sum(chunk.cloud_only_bytes for chunk in self.chunks)

    @property
    def known_bytes(self) -> int:
        return sum(item.size for item in self.known)


def is_known(
    item: scanner.ScannedFile, collection: str, archive_catalog: catalog.Catalog, bucket: str | None
) -> bool:
    """The catalog holds a verified object in ``bucket`` at this path, with the file's size
    and a modified time recorded for that path. No bucket known: nothing is known."""
    if bucket is None:
        return False
    return any(
        record.size == item.size and item.mtime_ns in record.recorded_times()
        for record in archive_catalog.records_at_path(collection, item.rel_path, bucket)
    )


def split(
    files: Sequence[scanner.ScannedFile],
    size: int,
    *,
    collection: str = "",
    archive_catalog: catalog.Catalog | None = None,
    bucket: str | None = None,
) -> Split:
    """Group the files to read into chunks, in scan order.

    A chunk closes before a cloud-only file whose download would take its cloud-only bytes
    over ``size``. Files already on the disk download nothing, so they join the chunk being
    filled. A single cloud-only file larger than ``size`` gets a chunk of its own. With a
    catalog, files it already records as archived (``is_known``) are left out of the chunks.
    """
    result = Split()
    current: list[scanner.ScannedFile] = []
    cloud = 0
    for item in files:
        if archive_catalog is not None and is_known(item, collection, archive_catalog, bucket):
            result.known.append(item)
            continue
        adds = item.size if item.cloud_only else 0
        if current and adds and cloud + adds > size:
            result.chunks.append(Chunk(len(result.chunks) + 1, tuple(current)))
            current, cloud = [], 0
        current.append(item)
        cloud += adds
    if current:
        result.chunks.append(Chunk(len(result.chunks) + 1, tuple(current)))
    return result


def refresh(chunk: Chunk) -> Chunk:
    """The chunk with each file's size and cloud-only flag read again.

    A file can be downloaded, or made cloud-only again, after the scan. A file that cannot be
    read now keeps its scanned values: hashing reports it.
    """
    files: list[scanner.ScannedFile] = []
    for item in chunk.files:
        try:
            now = os.stat(item.io_path, follow_symlinks=False)
        except OSError:
            files.append(item)
            continue
        if not stat.S_ISREG(now.st_mode):
            files.append(item)
            continue
        files.append(replace(item, size=now.st_size, cloud_only=scanner.is_cloud_only(now)))
    return Chunk(chunk.number, tuple(files))


def _free(root: Path, disk_usage: Callable[[Path], int] | None) -> int:
    return disk_usage(root) if disk_usage is not None else shutil.disk_usage(root).free


def wait_for_space(
    chunk: Chunk,
    root: Path,
    *,
    disk_usage: Callable[[Path], int] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    waiting: Callable[[int, int], None] | None = None,
    stop: Callable[[], bool] | None = None,
    poll: float = POLL_SECONDS,
) -> Chunk | None:
    """The chunk, read again, once its cloud-only files fit on the disk with 1 GB to spare.

    When they do not fit, ``waiting(needed, free)`` is called once, then the free space is
    checked again every ``poll`` seconds. Returns None when ``stop`` returns True while
    waiting. Ctrl+C (KeyboardInterrupt) is left to the caller. Nothing is removed: the user
    frees the space.
    """
    told = False
    while True:
        chunk = refresh(chunk)
        needed = chunk.needed_bytes
        if not needed:
            return chunk
        free = _free(root, disk_usage)
        if free >= needed:
            return chunk
        if not told:
            told = True
            if waiting is not None:
                waiting(needed, free)
        if stop is not None and stop():
            return None
        sleep(poll)


def unread_plan(
    files: Sequence[scanner.ScannedFile], collection: str, bucket: str | None
) -> plan.ArchivePlan:
    """A plan that uploads every file, made without reading them, for an upper-bound cost.

    Its entries have no SHA-256: it is only for ``cost.estimate``, never carried out.
    Duplicates and files already archived are found once each chunk is read, so the real
    cost can only be lower.
    """
    upper = plan.ArchivePlan(collection=collection, bucket=bucket)
    for item in files:
        hashed = scanner.HashedFile(item, "", item.size, item.mtime_ns)
        upper.entries.append(
            plan.PlanEntry(hashed, plan.Action.UPLOAD, plan.key_for(collection, item.rel_path))
        )
    return upper


@dataclass(frozen=True)
class ChunkDone:
    """One chunk carried out: its hashes, its plan and the archive result."""

    chunk: Chunk
    hashes: scanner.HashResult
    plan: plan.ArchivePlan
    result: archive.ArchiveResult


@dataclass
class ChunkedRun:
    chunks: list[Chunk]
    done: list[ChunkDone] = field(default_factory=list)
    interrupted: bool = False

    @property
    def hashes(self) -> scanner.HashResult:
        """The hashes of every chunk carried out, together."""
        together = scanner.HashResult()
        for item in self.done:
            together.hashed += item.hashes.hashed
            together.changed += item.hashes.changed
            together.unreadable += item.hashes.unreadable
        return together

    @property
    def results(self) -> Iterator[archive.FileResult]:
        for item in self.done:
            yield from item.result.results

    @property
    def archived(self) -> list[archive.FileResult]:
        return [result for done in self.done for result in done.result.archived]

    @property
    def archived_bytes(self) -> int:
        return sum(item.size for item in self.archived)

    @property
    def failures(self) -> list[archive.FileResult]:
        return [result for done in self.done for result in done.result.failures]

    @property
    def not_started(self) -> list[Chunk]:
        """Chunks not carried out, because the run stopped first."""
        started = {item.chunk.number for item in self.done}
        return [chunk for chunk in self.chunks if chunk.number not in started]


def carry_out_in_chunks(
    chunks: Sequence[Chunk],
    *,
    root: Path,
    collection: str,
    s3: Any,
    bucket: str,
    source: Path,
    open_catalog: Callable[[], AbstractContextManager[catalog.Catalog]] = catalog.open_catalog,
    disk_usage: Callable[[Path], int] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    waiting: Callable[[Chunk, int, int], None] | None = None,
    planned: Callable[[Chunk, scanner.HashResult, plan.ArchivePlan], None] | None = None,
    progress: Callable[[archive.FileResult], None] | None = None,
    chunk_done: Callable[[ChunkDone], None] | None = None,
    stop: Callable[[], bool] | None = None,
    part_size: int = storage.PART_SIZE,
    prepare: Callable[..., media.Prepared] = media.prepare,
    previews: media.Previews = media.ALL_PREVIEWS,
    pacer: pacing.Pacer | None = None,
    poll: float = POLL_SECONDS,
) -> ChunkedRun:
    """Archive the chunks one after the other, each as its own batch with its own manifest.

    For each chunk: wait for space (``waiting(chunk, needed, free)`` when it has to wait),
    hash its files, plan them against the catalog (so files archived by an earlier chunk
    count as archived, and duplicates of them become aliases), then ``archive.carry_out``.
    ``planned`` is called before the uploads and ``chunk_done`` after each chunk. The run
    stops, with ``interrupted`` set, on Ctrl+C, when ``stop`` returns True before a chunk or
    while waiting, or when a chunk's own run was stopped. Raises archive.WrongBucket as
    ``carry_out`` does.
    """
    run = ChunkedRun(chunks=list(chunks))
    for chunk in chunks:
        if stop is not None and stop():
            run.interrupted = True
            break
        try:
            hashes = _hash_when_it_fits(chunk, root, disk_usage, sleep, waiting, stop, poll)
            if hashes is None:
                run.interrupted = True
                break
            with open_catalog() as archive_catalog:
                chunk_plan = plan.build_plan(hashes, collection, archive_catalog, bucket)
                if planned is not None:
                    planned(chunk, hashes, chunk_plan)
                # Ctrl+C during the uploads is handled by carry_out itself.
                result = archive.carry_out(
                    chunk_plan,
                    s3,
                    bucket,
                    archive_catalog,
                    source=source,
                    part_size=part_size,
                    progress=progress,
                    prepare=prepare,
                    stop=stop,
                    previews=previews,
                    pacer=pacer,
                )
        except KeyboardInterrupt:
            run.interrupted = True
            break
        done = ChunkDone(chunk, hashes, chunk_plan, result)
        run.done.append(done)
        if chunk_done is not None:
            chunk_done(done)
        if result.interrupted:
            run.interrupted = True
            break
    return run


def _hash_when_it_fits(
    chunk: Chunk,
    root: Path,
    disk_usage: Callable[[Path], int] | None,
    sleep: Callable[[float], None],
    waiting: Callable[[Chunk, int, int], None] | None,
    stop: Callable[[], bool] | None,
    poll: float,
) -> scanner.HashResult | None:
    """Wait until the chunk fits, then hash it. None when stopped."""

    def told(needed: int, free: int) -> None:
        if waiting is not None:
            waiting(chunk, needed, free)

    while True:
        ready = wait_for_space(
            chunk, root, disk_usage=disk_usage, sleep=sleep, waiting=told, stop=stop, poll=poll
        )
        if ready is None:
            return None
        listing = scanner.ScanResult(root=root, files=list(ready.files))
        try:
            return scanner.hash_files(listing, disk_usage=disk_usage, stop=stop)
        except scanner.ReadingStopped:
            return None
        except scanner.NotEnoughSpace:
            # The space was taken between the check and the hashing: wait again.
            chunk = ready
            sleep(poll)
