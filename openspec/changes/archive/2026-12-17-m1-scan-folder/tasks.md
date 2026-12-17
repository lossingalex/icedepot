# Tasks

## 1. Core scanner

- [x] 1.1 `core/scanner.py`: walk without following links or junctions, NFC relative paths, sorted, size and modified time
- [x] 1.2 Ignore rules (defaults plus extra patterns), Google pointer files, library bundles, unreadable entries
- [x] 1.3 Cloud-only detection from stat values (macOS dataless flag, Windows recall and offline attributes)
- [x] 1.4 Hashing: SHA-256 in chunks, changed-while-reading check, free space check for cloud-only files, duplicates inside the folder
- [x] 1.5 Tests in temporary folders for every scenario of `folder-scan`

## 2. Command

- [x] 2.1 `icedepot scan FOLDER [--hash] [--ignore PATTERN]...`
- [x] 2.2 Tests: list only reads no content, hash with duplicates, missing folder, not enough space

## 3. Safety test

- [x] 3.1 `tests/unit/test_no_local_deletes.py`: AST check for delete, move, rename and trash calls, with the settings-file exception named

## 3b. Review round 1

- [x] 3b.1 Hash keeps the size and modified time read at hashing time; test edits a file between scan and hash
- [x] 3b.2 Refuse a chosen folder that is, or is inside, a library bundle
- [x] 3b.3 Explicit stack instead of recursion; empty files left out of duplicates; NFC ignore matching; NFC name clashes and non-Unicode names listed as unreadable; `.Name.icloud` stubs skipped; aliased `os`/`shutil` imports caught by the safety test; singular and plural in the output
- [x] 3b.4 Manual CI run with Windows: run 49990445556 on ac2f02d, green on Windows, macOS and Linux, Python 3.11 to 3.13
- [x] 3b.5 Review round 2 nits: duplicate group size from hashing, "1 byte", a file swapped for a link after the listing is not read

## 4. Docs and verify

- [x] 4.1 README (the new command) and CHANGELOG
- [x] 4.2 `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Archive this change on the same branch before merge
- Maintainer's manual check on a Mac (optional): `icedepot scan` on an iCloud Drive folder with "Optimize Mac Storage" shows cloud-only files
