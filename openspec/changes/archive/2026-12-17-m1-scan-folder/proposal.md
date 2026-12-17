# Proposal

## Why

M1 archives a folder. Every later step (estimate, thumbnails, upload, verify, "safe to delete") starts from the same thing: the list of files in the chosen folder, with their size, dates and SHA-256. `docs/SPEC.md` sections 4.1, 4.5, 5.1 (steps 2 and 3), 5.5, 7 and 13 describe that scan. This is the first M1 piece: it turns the scan and hash steps into requirements and builds them, read-only, with no AWS call.

## What Changes

- New core scanner: walks the chosen folder without following symbolic links or junctions, and lists each file with its relative path (Unicode NFC, `/` separators), size and modified time.
- Ignore rules (built-in defaults: `.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini`, and temporary files), plus extra patterns given by the caller. Ignored files are counted and listed in the result.
- Choosing a library bundle (or a folder inside one) as the folder is refused.
- File names are checked: names that are not valid Unicode, and names that become the same after NFC normalization, are listed as unreadable instead of archived under a clashing key.
- Cloud-synced folders (5.5): hidden `.Name.icloud` stubs (macOS 13 and earlier) are skipped and listed; cloud-only files are flagged (the dataless flag on macOS; the recall-on-access, recall-on-open and offline attributes on Windows), with their total size; Google pointer files (`.gdoc`, `.gsheet`, `.gslides` and the like) are skipped and listed; library bundles such as `.photoslibrary` are never entered and are listed.
- Files and folders that cannot be read are listed with the reason; the scan goes on.
- Hashing: SHA-256 for every file, read in chunks. A file whose size or modified time changes while it is read is reported as changed, not given a hash. Before reading cloud-only files, the free disk space is checked against their total size, and hashing stops with a clear message if there is not enough room.
- Duplicates inside the folder (same SHA-256) are grouped and reported. Duplicates against the archive need the catalog and come in a later piece.
- New command `icedepot scan FOLDER [--hash] [--ignore PATTERN]...`: prints the summary and the skipped, cloud-only, unreadable and duplicate lists. Without `--hash` it only lists, so it never downloads cloud-only files. It makes no AWS call.
- New safety test (13): the source code calls no function that deletes, moves, renames or trashes a file, except IceDepot's own settings file in the app data folder, which is replaced in one step when saved.

## Not in this piece

Carried to later M1 pieces, so nothing from the plan is dropped:
- Duplicates against the catalog and aliases (4.1, 8): the catalog piece.
- Size and type filters, and editing ignore rules in settings (4.1): the archive flow piece, which also adds the folder picker and the web page for scanning (5.1 step 1). The convention "core, CLI, then web page" is met there, because a scan page alone would have nothing to do next.
- Key length limit (1,024 bytes) and collection names (7): the upload piece, which builds keys.
- Progress while hashing: the core takes a progress callback; the archive flow piece shows it in the CLI and the web page, together with upload progress.
- Cloud-only detection is tested with fake stat values. Google Drive for desktop on Windows (its own `G:` drive) is not known to set the recall attributes; the maintainer's manual check on Windows confirms it or it is noted as a gap.

## Capabilities

### New Capabilities

- `folder-scan`: listing a chosen folder read-only, ignore rules, cloud-only and pointer-file detection, hashing, duplicates inside the folder.

### Modified Capabilities

- `command-line`: adds the `scan` command.
- `quality-checks`: adds the "no local delete" safety test.

## Impact

- New `src/icedepot/core/scanner.py`, CLI command in `src/icedepot/cli/main.py`.
- Tests in `tests/unit/core/test_scanner.py`, `tests/unit/test_cli_scan.py`, `tests/unit/test_no_local_deletes.py`. All use temporary folders.
- README (the new command) and CHANGELOG.
- No new dependency. No change to `docs/SPEC.md`: the plan does not change.
- Safety: the scanner only opens files for reading (rule 2). It makes no network call (rule 5).
