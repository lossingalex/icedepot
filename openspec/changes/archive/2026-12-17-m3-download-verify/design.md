## Context

`m3-restore-requests` added restore baskets in `restores.sqlite`, restore requests and status. Each basket item has its key, collection, path in the collection, size and SHA-256 from the catalog, and a state (basket, requested, ready, expired, failed). This change adds the last step of SPEC 5.3: download, verify, place the files in the chosen folder, and the free-download mode of SPEC 4.4.

Safety rule 2 says no code path deletes, moves, renames or trashes a local file, and a test enforces it with a single exception (the settings file). The usual way to download safely (write a temporary file, then rename it once checked) needs a rename.

## Goals / Non-Goals

**Goals:** download ready files of a requested basket with SHA-256 verification; never overwrite or remove a local file; resume after a stop; count downloads per month and offer free-download mode for downloads and requests; command line and web page.

**Non-Goals:** downloading files that are not in a basket; downloading previews or thumbnails; seeing downloads made outside IceDepot or from another computer (the free allowance count is local); changing the restore email function.

## Decisions

1. **Write straight to the final name, created exclusively.** The file is opened with exclusive create (`open(path, "xb")`), so it can never replace an existing file, and no temporary file needs renaming. While it downloads, its record in `restores.sqlite` says `downloading`, and the pages and commands show it that way. Alternative: a temporary `.part` file renamed when verified; rejected because it needs a new exception to the safety test, which is the maintainer's call.
2. **A file already there.** If the target exists and has the item's size and SHA-256, it counts as verified and nothing is downloaded (no cost). Otherwise the next free name is used: `name (restored).ext`, then `name (restored 2).ext`, and so on.
3. **Resume.** A record in state `downloading` whose file still exists and is not larger than the item is resumed: IceDepot hashes the bytes already there and asks S3 for the rest with a `Range` header, appending to the same file. Appending to a file that IceDepot created and recorded as unfinished is the only change ever made to an existing local file. If the file is gone, the download starts again at the same path.
4. **Damaged files stay.** When the SHA-256 differs, the file is recorded as damaged and reported with its path; IceDepot does not remove it. Running the download again writes a new copy to a new name. The report says the damaged copy can be deleted by the user.
5. **Safe paths.** The target is `<folder>/<collection>/<path>`. A collection or path part that is empty, `.` or `..`, contains a backslash or a NUL, or (on Windows) a colon, is refused for that file, and the resolved target must stay inside the folder.
6. **Free allowance.** A table `fetched(month, bytes)` adds the bytes received from S3 for each download, by UTC month. Allowance left = free GB per month from the price file (100) times 10^9, minus this month's count. Free-download mode for a download takes the ready files in basket order while their sizes fit the allowance left; the rest are reported as waiting for next month. For a request, the allowance left also subtracts the size of files requested this month that are not downloaded yet; the files that do not fit move to a new open basket of the same bucket (a database change, no file is touched). A file larger than the whole allowance can never fit; it is named, with a hint to request without free-download mode.
7. **Web download in the background.** The basket page starts the download in a worker thread and shows progress (files done, bytes) from an in-memory state, refreshing every few seconds while it runs. Only one download runs at a time. The results stay in `restores.sqlite`.
8. **Check before download.** The command and the page ask S3 for the basket's status first (HeadObject), so a copy that expired is not requested.

## Risks / Trade-offs

- A file being downloaded has its final name before it is complete or checked. The record, the command output and the page say so, and the next run resumes it. Mitigation accepted over a new safety exception; the maintainer may choose otherwise.
- The free allowance is account-wide; IceDepot counts only its own downloads on this computer. The command and the page say so next to the number.
- A damaged copy stays on disk until the user deletes it.
