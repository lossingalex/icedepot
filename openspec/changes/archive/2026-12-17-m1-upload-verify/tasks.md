# Tasks

## 1. Setup

- [x] 1.1 Add `awscrt` as a direct dependency in `pyproject.toml` (same version floor `boto3[crt]` brings) with the reason in the change, run `uv lock` and verify `uv sync --locked` succeeds

## 2. Catalog additions

- [x] 2.1 Add `reuse_for_upload`, `mark_verified`, `has_alias`, `finish_batch` and `object_by_id` to `core/catalog.py`, with tests in `tests/unit/core/test_catalog.py` (a verified row's key cannot change; a read-only catalog refuses all of them)

## 3. S3 writes and checks (`core/storage.py`)

- [x] 3.1 Add the S3 test helper (`tests/s3_checksums.py`) that stores, checks and returns CRC64NVME around a moto client, with a test that a wrong checksum is refused with `BadDigest`
- [x] 3.2 Implement the CRC64NVME helpers, part size choice and `upload` (single and multipart, SHA-256 while reading, stat check, `IfNoneMatch="*"`, metadata, `DEEP_ARCHIVE`), and verify with tests: small file, empty file, multipart with 5 MiB parts, file changed before and during upload (nothing stored), taken key (412) raised as its own error, `BadDigest` reported
- [x] 3.3 Implement `head` and `differences` (size, CRC64NVME, checksum type, storage class, `icedepot-sha256`) and verify with tests for a match and for each kind of mismatch
- [x] 3.4 Implement `put_manifest` (gzip JSON lines, `STANDARD`, conditional) and verify the manifest round-trips in a test

## 4. Carrying out a plan (`core/archive.py`)

- [x] 4.1 Implement `carry_out(plan, …)`: batch start and finish, upload, verify, catalog rows in the designed order, taken-key handling (same content verified and recorded, other content renamed), aliases for both duplicate kinds, manifest, result with per-file outcomes and a progress callback; verify with tests covering each requirement of `specs/archive-upload` (including the earlier-run and key-taken scenarios, a failure that does not stop other files, and that the folder's files are unchanged afterwards)

- [x] 4.2 Review round 1: look before a large upload (HeadObject, local CRC for the same content), clean stop on Ctrl+C (manifest and batch finished, `interrupted`), and `uploaded_in_batch` in the manifest; verify with tests for a large file found, renamed before sending, changed or unreadable, and a run stopped halfway then run again

## 5. Command line

- [x] 5.1 Make `icedepot archive FOLDER` archive: sign-in and health checks before reading, plan, confirmation and `--yes`, one line per file, summary and exit codes; update `--help` texts; verify with `tests/unit/test_cli_archive.py` using a moto-backed fake connection (first archive, nothing to do, user says no, not signed in, bucket problem, a changed file)

## 6. Quality checks and docs

- [x] 6.1 Add `tests/unit/test_no_overwrites.py` (AST: `put_object`, `complete_multipart_upload` and `copy_object` need `IfNoneMatch="*"`; `upload_file`, `upload_fileobj`, `copy` and `put` refused) and verify it fails on a planted example
- [x] 6.2 Add the real-bucket test to `tests/integration/test_real_bucket.py` (`aws` marker) and verify it is skipped without `ICEDEPOT_TEST_BUCKET`
- [x] 6.3 Update `README.md` usage and `CHANGELOG.md` (Unreleased) for `icedepot archive`, and verify `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Review by the reviewer session, fix findings until clear.
- Archive the change on the same branch, run `openspec validate --all --strict`, wait for green CI (full matrix run by hand), squash merge.
