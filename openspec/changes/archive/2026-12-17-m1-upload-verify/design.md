# Design

## Context

See proposal.md for why. The plan (`core/plan.py`) already gives each hashed file an action and a key, and the catalog (`core/catalog.py`, schema v1) already has the `objects`, `aliases` and `batches` columns this piece fills. `auth.Connection.client("s3")` gives an S3 client with `IceDepotUser` credentials that adds `ExpectedBucketOwner` to every call. `IceDepotUser` may `PutObject` and `GetObject` anywhere in the bucket but may not delete under `data/`, and has no `s3:AbortMultipartUpload`. The bucket has versioning on and a lifecycle rule that removes unfinished multipart uploads after 7 days.

Checked for this piece (2026-12-17):
- S3 conditional writes: `If-None-Match: *` works on `PutObject` and `CompleteMultipartUpload`; on a versioned bucket it fails with 412 when a current version exists. A 409 can happen when a delete races the write.
- Full-object checksums: CRC64NVME, CRC32 and CRC32C can be full-object checksums for multipart uploads; the whole-object value is given on `CompleteMultipartUpload` and S3 answers `BadDigest` when it does not match.
- moto 5.2.7: honours `IfNoneMatch` on both calls, stores `StorageClass` and metadata, and echoes the full-object checksum of a multipart upload on HeadObject. It does not store or check the CRC64NVME of a single `PutObject`.

## Goals / Non-Goals

**Goals:**
- What S3 stores is provably the bytes whose SHA-256 the scan computed.
- No write can replace an existing object, whatever the catalog says.
- A run that stops at any point can be run again safely and ends in the same state.

**Non-Goals:**
- Speed: one file and one part at a time is enough for the M1 exit criterion (10 GB). Parallel transfers come later.
- Resuming a multipart upload part by part across restarts (job queue piece).

## Decisions

### Our own upload loop instead of s3transfer
`boto3`'s `upload_file` reads the file in its own threads and cannot carry `IfNoneMatch` on the completing call in the installed s3transfer, nor let us check the SHA-256 of the bytes it sent. IceDepot reads the file itself, sequentially:
- Up to 64 MiB: read it whole, compute SHA-256 and CRC64NVME, compare with the hash, then one `PutObject` with `ChecksumCRC64NVME` and `IfNoneMatch="*"`.
- Larger: `CreateMultipartUpload` (`ChecksumAlgorithm=CRC64NVME`, `ChecksumType=FULL_OBJECT`, storage class, metadata), then for each part `UploadPart` with the part's CRC64NVME while the running SHA-256 and full-object CRC are updated. After the last part, stat the file and compare SHA-256, size and modified time. Only then `CompleteMultipartUpload` with the full-object CRC64NVME, `ChecksumType=FULL_OBJECT` and `IfNoneMatch="*"`.
- Part size: 64 MiB, or the smallest whole number of MiB that keeps the file within 10,000 parts.

Alternative: s3transfer with a post-upload HeadObject check. Rejected: the file could change between hashing and reading, and the archive would hold bytes no one hashed.

A changed file's multipart upload is never completed. `IceDepotUser` cannot abort it, and it does not need to: the lifecycle rule removes it after 7 days (it is billed for those days as stored parts).

### CRC64NVME from awscrt
`awscrt.checksums.crc64nvme(data, previous)` gives a running CRC, so the full-object value is computed in the same read as the SHA-256. The value is sent as base64 of the 8 big-endian bytes, as S3 expects. `awscrt` is already installed by `boto3[crt]`; it becomes a direct dependency because core imports it.

### Taken keys
A 412 from `PutObject` or `CompleteMultipartUpload` means the key holds a current object. IceDepot calls HeadObject: the same `icedepot-sha256` and size means an earlier run stored it, so it is verified and recorded (the bytes are not sent again). Otherwise the file gets the next free numbered key, avoiding keys in the catalog and keys of this batch, and is uploaded again (at most 20 tries, then reported). A multipart upload that hits 412 at completion is left for the lifecycle rule; the retry starts a new one.

### Look before a large upload
For a file that goes up in parts, IceDepot calls HeadObject on the key first. A taken key is handled as above before any part is sent; for the same content, the local file is read once more to compute its CRC64NVME (and check its SHA-256), which is far cheaper than sending it. Single uploads skip the look: a refused PutObject costs one request, and If-None-Match still covers the race for both.

### Stopping
Ctrl+C raises KeyboardInterrupt between or inside S3 calls. `carry_out` catches it, writes the manifest for what is verified, finishes the batch with `interrupted` in its report, and returns the result marked `interrupted`; the command prints the summary, says to run the same command again, and exits with 130. A part upload in flight is abandoned to the lifecycle rule. The next run's plan sees verified files as already archived, and anything S3 stored without a catalog record is found by the taken-key path.

### Batches of objects found in the bucket
An object found already stored (same content at the key) is recorded in the current batch, the one that checked it. Its manifest line also carries `uploaded_in_batch`, the batch from its own `icedepot-batch` metadata, so the two can be told apart. The catalog's `batch_id` stays the recording batch, since the uploading batch may not exist in this catalog (foreign key).

### Verification
HeadObject with `ChecksumMode=ENABLED`, then compare `ContentLength`, `ChecksumCRC64NVME`, `ChecksumType` (`FULL_OBJECT` when present), `StorageClass` and `Metadata["icedepot-sha256"]`. Deep Archive objects answer HeadObject without a restore.

### Catalog order of writes
Nothing is written to the catalog for a file until S3 has accepted it. Then: insert the object as `uploading` (with version ID), check it, set it to `verified` with storage class, checksum and upload time. A file whose plan reused an existing `uploading` or `missing` row (an earlier interrupted run) updates that row instead of inserting. This keeps the plan's rule that an unfinished upload of the same file is retried at its key, and never leaves a row for a file that S3 never stored, so a failed or changed file does not cause a needless ` (2)` rename next time.

New catalog methods: `reuse_for_upload` (points an unfinished row at the new upload: key, modified time, batch, version ID; refused for a verified row), `mark_verified` (storage class, checksum, version ID, upload time), `object_by_id`, `has_alias` and `finish_batch`. No schema change.

### Batch ID and manifest
Batch ID: UTC time plus 6 random hex characters (`20261217T064209Z-3f9a1c`), unique without coordination. The manifest is built in memory (a few hundred bytes per file), gzip-compressed and written with `IfNoneMatch="*"`, `STANDARD`, `ContentType=application/x-ndjson`, `ContentEncoding` left unset so tools download the `.gz` as is. A manifest failure is reported; the catalog keeps the verified objects (a later rebuild can use their object metadata, as section 7 plans).

### Command flow
`run_archive` without `--dry-run`: validate the collection, get the overview that `icedepot status` uses (`auth.connect()` then `health.check_bucket`), stop unless signed in as `READY` with no bucket problem, open the catalog for writing, scan, hash, plan, print the plan, confirm (`typer.confirm`, skipped by `--yes`; no answer counts as no), then `archive.carry_out(...)` with a progress callback that prints one line per file. The overview function is looked up when the command runs, so tests replace it with a fake built on moto. Files that could not be hashed, keys that are too long, and failures of the run all make the exit status non-zero.

### Tests
- moto for S3, with a small test helper that registers botocore event handlers on the client to store the CRC64NVME sent with `PutObject`, refuse a wrong one with `BadDigest`, and return it on HeadObject, which moto does not do for single uploads.
- Small part size (5 MiB, S3's minimum) passed in tests for multipart.
- An AST test for the new quality rule: every `put_object`, `complete_multipart_upload` and `copy_object` call passes `IfNoneMatch="*"`; `upload_file`, `upload_fileobj`, `copy` and the resource API's `put` are refused.
- A real-bucket test (`aws` marker) uploads two small files (one multipart) under a unique `_test/` prefix, away from `data/`, and checks HeadObject on S3 itself. It leaves the objects (the user role cannot delete them), a few KB in Deep Archive, billed as 40 KB each for 180 days, a fraction of a cent.

## Risks / Trade-offs

- [One file at a time is slow on fast links] → Fine for M1; parallel uploads come with the job queue.
- [64 MiB held in memory per part] → One part at a time, so at most about 64 MiB (larger only for files over 625 GiB).
- [A changed file's parts cost storage for up to 7 days] → Rare, small, and the lifecycle rule ends it; the report tells the user to archive the file again.
- [moto does not check CRC64NVME on single uploads] → The test helper emulates S3's check; the real-bucket test covers S3 itself.
- [S3 returns no `ChecksumType` on some answers] → The type is checked only when present; the checksum value is always checked.
