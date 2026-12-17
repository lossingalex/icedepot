## Why

Code scanning flagged the restore basket's add route: when adding files failed, it answered with the text of the error. Some of those errors carry the text of a database or file error from the restore file or the catalog, which the requirement "No error details in responses" keeps out of responses. The restore pages showed the same errors in their error banner.

## What Changes

- The add route answers in fixed words: "Nothing is archived yet." when there is no archive, a fixed text for a folder, month or search that cannot be used, and a fixed text that points to the terminal window when the restore file or the catalog fails. The error itself goes to the log.
- Core: the restore file's own read, write and open failures raise `StoreError`, a kind of `RestoreError`, so the pages can tell them from IceDepot's own messages.
- Restore pages: a `StoreError` or a catalog error shows a fixed text that says where the details are; IceDepot's own messages (empty basket, unknown basket, and so on) are unchanged.

## Capabilities

### New Capabilities

### Modified Capabilities
- `local-web-server`: a scenario for the restore pages.

## Impact

`core/restore.py`, `web/restore.py`, tests. No new dependency.
