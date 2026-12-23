# Proposal

## Why

An independent audit of the new archive page found five small faults and two details:

- The system stops the background service with a signal that ended IceDepot on the spot. The archive lock stayed in the bucket, the file under way was lost work, and the link file was not emptied.
- What an upload or a review learned from AWS never reached the menu, the lock sign or the sign-in page, which went on saying "signed in".
- One file with a date after the year 2262 stopped the review of its whole folder.
- A review and an upload at the same time each counted the free disk space for itself alone.
- A lock with an odd id in the bucket broke the unlock page.
- A typed path that the system refuses to look at gave an error page.
- Stopping IceDepot during a catalog sync spoke of an archive run, and a page could stop waiting for AWS a moment too early.

## What Changes

- The stop signal of the system does what Ctrl+C does. The system does not wait for ever, so after 60 seconds the file under way is cut short and the lock is given back.
- `icedepot service install` asks launchd to wait 90 seconds, and waits for an earlier service to end before it starts the new one.
- The app hears every answer of AWS that its uploads and reviews get.
- A file whose modified time cannot be saved is listed as one that cannot be read, and the others go on.
- The free space check leaves out what another folder at work still has to download to the same disk, and says so.
- A folder or file the system refuses to look at is refused with the reason.
- Only lock ids like the ones IceDepot makes are accepted.

## Not in this change

- Windows ends a program without a signal, so nothing changes there: the lock clears by itself within 15 minutes.
- A service installed before this change keeps launchd's 20 seconds until `icedepot service install` is run again.

## Impact

- `cli/main.py`, `core/service.py`, `core/archive_job.py`, `core/scanner.py`, `core/marker.py`, `web/runner.py`, `web/app.py`, `web/look.py`. No new dependency, no new AWS call.
