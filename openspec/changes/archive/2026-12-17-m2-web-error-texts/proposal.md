## Why

Code scanning flagged the preview route added in m2-previews: it answered with the text of an error, which can carry a local path or an S3 detail. The archive page did the same when a run stopped on an unexpected error. The page is only reachable from this computer with the launch token, but a web response is the wrong place for those details.

## What Changes

- The local web server answers errors in fixed words it chose, and writes the error itself (with its traceback when unexpected) to the terminal window where IceDepot runs.
- Preview route: fixed texts for not signed in (now 503, with no S3 call), another bucket (409), a failed download (502) and an unreadable catalog (503).
- Archive page: an unexpected error shows a fixed text that says where the details are.
- IceDepot's own expected messages (not signed in, lock held, bucket problems) are unchanged: they are written for the user.

## Capabilities

### New Capabilities

### Modified Capabilities
- `local-web-server`: error details stay out of responses.

## Impact

`web/previews.py`, `web/archive.py`, `core/previews.py` (new `NotSignedIn`), tests. No new dependency.
