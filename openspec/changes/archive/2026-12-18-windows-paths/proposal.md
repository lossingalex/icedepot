# Proposal

## Why

M6 (Windows parity) asks the same test plan to pass on Windows. SPEC 7 and 12 list what Windows needs for paths: long paths, files locked by another program while they are read, Unicode NFC, and characters Windows does not allow, replaced only when restoring to Windows. NFC is done already (keys and relative paths are NFC on every system). The rest is not:

- A path of 260 characters or more cannot be opened on Windows unless the system's long path setting is on, so deep photo folders fail to scan, hash, upload or restore.
- A file another program holds open for itself (an open Outlook data file, a sync app, an antivirus scan) fails with a bare "Permission denied".
- A restore to Windows refuses any name with a colon, and fails on other names Windows does not allow (`?`, `*`, `"`, `<`, `>`, `|`, trailing dots or spaces, device names such as `CON`), which are common in files that come from a Mac.

## What Changes

- New `core/local_paths.py`: text handling only.
  - Long paths: on Windows, a path of 248 characters or more is opened with the `\\?\` prefix (`\\?\UNC\` for network paths), after normalizing it. Paths shown to the user, kept in the catalog or in download records have no prefix.
  - Files in use: Windows' sharing and lock violations (errors 32 and 33) are told in plain words: the file is in use by another program, close it and archive the folder again.
  - Windows names: each character Windows refuses (`< > : " / \ | ? *` and control characters) becomes `_`; trailing dots and spaces become `_`; a device name (`CON`, `PRN`, `AUX`, `NUL`, `COM0-9`, `LPT0-9`, `CONIN$`, `CONOUT$`) with or without an extension gets `_` after its base (`CON.txt` becomes `CON_.txt`).
- Scan and hash: folders are listed and files read through the long path form on Windows. A file in use is tried again (3 tries, 2 seconds apart) before it is reported as in use. Safe-to-delete checks, chunked mode and uploads read through the same long path form; an upload of a file in use fails with the same plain words.
- Restore downloads: on Windows, each folder and file name of a restored item goes through the Windows name rules; the key in the archive keeps the original name. Files that got a new name are listed after the download, in the terminal and on the basket page. A backslash in a name is replaced on Windows and still refused elsewhere; `..`, `.`, empty parts and NUL are refused everywhere. Downloads open and create files through the long path form.

### Out of scope

The archive keys do not change (SPEC 7: characters invalid on Windows are kept in the key). Two archived names that become the same name on Windows (`a:b.jpg` and `a_b.jpg`) are restored side by side through the existing "(restored)" rule, never over each other.

## Capabilities

### Modified Capabilities

- `folder-scan`: long paths and files in use on Windows.
- `archive-upload`: files in use on Windows.
- `restore-downloads`: Windows names at restore, long paths, and the safe path rule.

## Impact

- New `src/icedepot/core/local_paths.py`; `core/scanner.py`, `core/download.py`, `core/storage.py`, `core/archive.py`, `core/report.py`, `core/chunks.py`; `cli/restore.py` and the basket page list renamed files.
- Tests: name rules and prefix rules for Windows run on every system; real long paths are written, scanned, hashed and read back on the Windows CI runner only.
- No new dependency. Safety rules unchanged: local files are still only read, and a restore still never replaces a local file.
- Not tried on a real Windows computer outside CI: OneDrive or antivirus locks, network drives.
