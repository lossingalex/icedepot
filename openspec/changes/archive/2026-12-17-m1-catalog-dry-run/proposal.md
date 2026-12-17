# Proposal

## Why

The scan piece (`folder-scan`) lists and hashes the files of a folder. Before anything is uploaded, IceDepot must know what it already holds, so it never uploads a file twice and never overwrites an archived object. That needs the local catalog (`docs/SPEC.md` section 8) and an archive plan that turns scanned files into S3 keys (sections 4.1 and 7). This second M1 piece builds both and lets the user see the plan with a dry run, read-only, with no AWS call. The upload piece then carries out the same plan.

## What Changes

- New local catalog: one SQLite file, `catalog.sqlite`, in the app data folder. It has a schema version and applies its own upgrades. It refuses a catalog made by a newer IceDepot and tells the user, without changing it. This piece creates the tables the archive flow needs first: `objects`, `aliases` and `batches`, with the columns of section 8. The other tables of section 8 (media, thumbs, jobs, restores, tags, notes, search, settings) come with the pieces that use them.
- Reading the catalog for a dry run never creates or changes the file.
- New archive plan, built from a hashed scan, a collection name and the catalog. For each file it decides one of:
  - **upload** under `data/<collection>/<relative path>`, normalized to Unicode NFC;
  - **already archived**: the catalog already has this path, verified, with the same SHA-256;
  - **duplicate of an archived file**: the same SHA-256 is already archived under another key; the path will be recorded as an alias, not uploaded;
  - **duplicate inside this batch**: the same content appears earlier in the folder; the path will be recorded as an alias of that file;
  - **renamed so nothing is overwritten**: the key is already taken by different content, so the file gets ` (2)` (or the next free number) before its extension;
  - **key too long**: the key would be over 1,024 bytes in UTF-8; the file is listed and not archived.
- Empty files are never treated as duplicates (they all share one hash), as in the scan.
- Collection names: the default is the chosen folder's name. A name that is empty, `.`, `..`, or holds `/`, `\`, control characters, or leading or trailing spaces is refused with a clear message.
- New command `icedepot archive FOLDER --dry-run [--collection NAME] [--ignore PATTERN]...`: scans, hashes and prints the plan (counts and sizes for each case, the renamed files with their new keys, the keys that are too long) and ends with "Dry run: nothing was uploaded and nothing was changed." It makes no AWS call. Without `--dry-run` it stops with a message that uploading is not built yet; the upload piece removes that stop.

## Not in this piece

Carried to later M1 pieces, so nothing from the plan is dropped:
- Cost estimate in the dry run (4.1 "upload cost and size preview", 5.1 step 4): the cost piece, which adds the price data file with the date the prices were checked (section 20, "Check at build time"). It adds its lines to this dry run.
- Writing to the catalog during an archive (objects, aliases, batch records), uploads, verification, manifests and the "safe to delete" report: the upload and verify pieces. This piece builds and tests the catalog functions they will call.
- Checking the bucket itself for an existing key (conditional writes with `If-None-Match`): the upload piece. The plan uses the catalog only, so a key written from another computer without a synced catalog is caught by the upload's conditional write.
- Catalog snapshots, rebuild from manifests and use from several computers (8, 8.1): the catalog snapshot piece.
- Size and type filters, ignore rules in settings, the folder picker, the web page for the archive flow and hashing progress: the archive flow piece (as noted in the scan change).

## Capabilities

### New Capabilities

- `catalog`: the local SQLite catalog: where it lives, schema versions and upgrades, read-only use, and the records of archived objects, aliases and batches.
- `archive-plan`: turning hashed files into S3 keys and deciding, per file, upload, already archived, duplicate (as an alias), renamed to avoid an overwrite, or key too long; collection names.

### Modified Capabilities

- `command-line`: adds the `archive` command with `--dry-run`.

## Impact

- New `src/icedepot/core/catalog.py` and `src/icedepot/core/plan.py`; CLI command in `src/icedepot/cli/main.py`.
- Tests in `tests/unit/core/test_catalog.py`, `tests/unit/core/test_plan.py` and `tests/unit/test_cli_archive.py`, all in temporary folders.
- README (the new command) and CHANGELOG.
- No new dependency: SQLite comes with Python. No change to `docs/SPEC.md`: the plan does not change.
- Safety: the dry run only reads local files and the catalog (rule 2) and makes no network call (rule 5). Never overwriting an archived key (rule 3) starts here: the plan never gives a new file a key the catalog already holds for other content.
