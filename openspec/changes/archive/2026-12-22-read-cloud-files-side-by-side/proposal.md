# Proposal

## Why

The review reads every file. A cloud-only file (Google Drive for desktop, iCloud Drive, OneDrive) is downloaded by that read, and files are read one at a time, so a folder of many small online-only photos takes the wait of each download, one after the other.

## What Changes

- Up to 8 cloud-only files are read, so downloaded, at the same time. Files of this computer are still read one at a time, beside them: several at once make a hard disk slower.
- A cloud-only file that cannot be read is tried once more at the end, alone, in case its download was refused because of the others.
- The free space check, the checks of each file and the order of the results stay the same.

## Capabilities

### Modified Capabilities

- `folder-scan`: cloud-only files read at the same time.

## Impact

- `core/scanner.py`, so the archive page, `icedepot archive`, `icedepot scan --hash` and chunked mode. No new dependency.
