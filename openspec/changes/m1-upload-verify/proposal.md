# Proposal

## Why

The first two M1 pieces scan and hash a folder (`folder-scan`) and turn it into an archive plan against the local catalog (`catalog`, `archive-plan`), shown with `icedepot archive --dry-run`. Nothing reaches the archive yet. This third piece carries out the plan: it uploads the originals to `data/` in Deep Archive, checks every object S3 stored, records it in the catalog and writes the batch manifest (`docs/SPEC.md` 4.1, 5.1 steps 6 and 7, and 7). It is the heart of the archive flow; thumbnails, the report and the other M1 items build on it.

## What Changes

- New upload of planned files, one file at a time:
  - Key from the plan, storage class `DEEP_ARCHIVE`, object metadata `icedepot-sha256`, `icedepot-mtime`, `icedepot-batch` and `icedepot-schema`.
  - Every upload carries a full-object CRC64NVME checksum that S3 checks on arrival, for single and multipart uploads alike. Files over 64 MiB go up in 64 MiB parts (larger parts only for files over 625 GiB, to stay within 10,000 parts).
  - IceDepot reads each file once while uploading and computes its SHA-256 on the way. If the SHA-256, size or modified time no longer match the hash from the scan, the upload is not finished, nothing is stored and the file is reported as changed.
  - Every write under `data/` and `_manifests/` is conditional (`If-None-Match: *`), so S3 itself refuses to overwrite an existing object (safety rule 3). When the key is taken, IceDepot reads that object's metadata: the same SHA-256 and size means a previous run already stored this file (for example it stopped before writing the catalog), so it is verified and recorded instead of uploaded again; other content means the file gets the next free ` (2)` key, as in the plan.
- Before a file that goes up in parts, IceDepot first looks at its key, so a large file is never sent only to be refused at the end; if the same file is already there, it is checked against a local checksum instead of being sent again.
- Ctrl+C stops the run cleanly: verified files keep their manifest, the batch is finished and marked as stopped, and running the same command again carries on.
- New verification after each upload: a HeadObject compares size, full-object CRC64NVME, checksum type, storage class and `icedepot-sha256` with the local values. Only a verified object is recorded as `verified` in the catalog.
- Catalog writes during an archive: a batch record (source, collection, start and finish, files, bytes, a short report), one object per uploaded file (`uploading` once S3 has it, then `verified`, with storage class, checksum, version ID and upload time), and an alias for each duplicate (of an archived file, or of a file uploaded earlier in the batch).
- New batch manifest `_manifests/<batch-id>.jsonl.gz` in `STANDARD`: one JSON line per object and per alias recorded in the batch, so the catalog can be rebuilt from the bucket later.
- `icedepot archive FOLDER` without `--dry-run` now archives: it checks the sign-in and the bucket health before reading any file, scans, hashes, prints the plan, asks for confirmation (`--yes` skips the question), uploads and verifies with one line per file, writes the manifest and prints a summary. Files that fail stay where they are and are listed; the command then exits with a non-zero status. Local files are only read.

## Not in this piece

Carried to later M1 pieces, so nothing from the plan is dropped:
- Resuming a multipart upload part by part after a restart, and the persistent job queue (4.1 "resumable uploads"): here an interrupted upload starts again from the beginning of that file on the next run, at the same key. Unfinished parts are removed by the bucket's lifecycle rule after 7 days.
- Several files or parts in parallel, and a progress bar inside a file.
- The dry-run label for an UPLOAD that resumes an unfinished upload (from the piece 2 review).
- Cost estimate before confirming (cost piece), thumbnails and previews (`_thumbs/`, 5.1 step 5) and media metadata such as `icedepot-captured`, the "safe to delete" report and "where did my files go" note, catalog snapshots, bucket README and `icedepot.json`, the write lock between computers (8.1), keep-awake, and the archive web page.
- An object at a taken key that carries IceDepot metadata but other content (for example from a lost catalog or another computer) is left as it is and renamed around, not recorded: adopting objects the catalog does not know belongs to the catalog rebuild and several-computers pieces (8 and 8.1), which read the manifests.
- Making the bucket itself refuse unconditional writes under `data/` (the `s3:if-none-match` condition key in the setup stack's policy): a later setup-template change, because it needs a stack update.
- `docs/spec/manifest-format.md`: the manifest format is defined in the `archive-upload` spec for now; the open-spec document is written when the layout is published.

## Capabilities

### New Capabilities
- `archive-upload`: uploading planned files to the archive, checking them, recording them in the catalog and writing the batch manifest.

### Modified Capabilities
- `command-line`: `icedepot archive FOLDER` without `--dry-run` archives the folder (replaces "Uploading is not available yet"), with `--yes`.
- `quality-checks`: a test checks that every S3 write in the code is conditional, so no code path can overwrite an archived object.

## Impact

- New `src/icedepot/core/storage.py` (S3 writes and checks) and `src/icedepot/core/archive.py` (carrying out a plan), small additions to `core/catalog.py` (mark verified, change an unfinished key, finish a batch; no schema change) and `cli/main.py`.
- Uses `awscrt` directly for CRC64NVME. It is already installed through `boto3[crt]`, which the project requires for `aws login` sessions; it is added to `pyproject.toml` as a direct dependency so the import does not rely on another package's extra.
- AWS permissions: only `s3:PutObject` (which also covers multipart uploads) and `s3:GetObject` (HeadObject), which `IceDepotUser` already has. No change to the setup stack.
- Safety rules: local files are only read (rule 2); writes to `data/` never overwrite (rule 3); tests use moto and temporary folders only (rule 1). moto does not store or check CRC64NVME for single uploads, so tests add that behaviour around the moto client, and a new real-bucket test (`aws` marker, skipped unless `ICEDEPOT_TEST_BUCKET` is set) checks it on S3 itself.
