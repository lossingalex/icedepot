# Design

## Walking the folder

`os.scandir`, recursive, with `follow_symlinks=False` everywhere. A symbolic link (file or folder) and a Windows junction are listed as skipped, never followed, so a link cannot pull in files outside the folder or loop. Junctions are found with the reparse tag `IO_REPARSE_TAG_MOUNT_POINT` from `lstat`, which works on Python 3.11 (`DirEntry.is_junction` is 3.12+).

On Windows, `DirEntry.stat(follow_symlinks=False)` comes from the directory listing and does not open the file, so a OneDrive or iCloud placeholder is not downloaded by the scan. On macOS, `lstat` reads `st_flags` without reading the data.

Entries are sorted by name so the output is the same on every run. Folders are walked with an explicit stack, not recursion, so very deep trees cannot hit Python's recursion limit.

The chosen folder is refused if it, or any parent of its resolved path, has a library bundle suffix.

Names are checked before use: a name that is not valid Unicode (on Linux, Python keeps undecodable bytes as lone surrogates) cannot become an S3 key and is listed as unreadable. Two names that become the same after NFC normalization would map to the same key; the second one is listed as unreadable, so nothing is silently merged.

## Cloud-only detection

| OS | Signal | Value |
|---|---|---|
| macOS | `st_flags & SF_DATALESS` | `0x40000000` (in `stat` only from Python 3.13, so the constant is defined here) |
| Windows | `st_file_attributes & (RECALL_ON_DATA_ACCESS \| RECALL_ON_OPEN \| OFFLINE)` | `0x400000`, `0x40000`, `0x1000` |
| Linux | none | never cloud-only |

The check is a small pure function over a stat result, so tests pass fake stat values instead of needing a real iCloud folder.

## Free space before hashing cloud-only files

Reading a cloud-only file downloads it. Before hashing, if any cloud-only files are in the list, the free space of the folder's disk (`shutil.disk_usage`) must be at least their total size plus 1 GB (10^9 bytes) of headroom. Otherwise hashing stops before reading anything, and the message gives both numbers. Chunked mode (v0.4) will lift this limit.

## Hashing

SHA-256 in 1 MiB chunks, opened `rb`. `stat` before and after; if size or `st_mtime_ns` differ, the file is reported as changed while reading, with no hash. The hash is stored with the size and modified time of the stat taken after reading, never with the listing's values, so a file edited between the scan and the hash cannot pair a new hash with old metadata. The listing time is not compared with the hash time: on NTFS a directory listing can lag behind the file's own values. Empty files are left out of duplicate groups. The hash step takes a progress callback so the CLI (and later the web page and job queue) can show progress.

## Ignore rules

`fnmatch` on the NFC form of the file name and of each pattern, case-insensitive. Hidden `.Name.icloud` stubs (macOS 13 and earlier) are skipped as placeholders: their real size is unknown. Defaults: `.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini`, `~$*` (Office lock files), `.~lock.*#` (LibreOffice lock files), `*.tmp`. Extra patterns from the caller add to them. Folders are not matched by ignore rules in this piece.

## No-local-delete test

An AST check over `src/icedepot`: calls to `os.remove`, `os.unlink`, `os.rmdir`, `os.removedirs`, `os.rename`, `os.renames`, `os.replace`, `shutil.rmtree`, `shutil.move`, and any `.unlink(`, `.rmdir(`, `.rename(`, `.replace(` method call, and any import of `send2trash`. `os` and `shutil` imported under another name (`import shutil as sh`) are followed. `str.replace` looks the same as `Path.replace` in the AST, so `.replace(` calls with two arguments (the `str.replace` shape) are allowed; one-argument `.replace(` calls are only allowed in `core/config.py`, which replaces its own settings file. Any new exception must be added to the test by name, so it shows up in review.
