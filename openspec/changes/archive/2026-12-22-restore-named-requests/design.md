## Context

See the proposal. Requests, checks and downloads work as before.

## Decisions

- **One button per speed** rather than a choice and one button: without JavaScript a single button could not name the price of the speed chosen.
- **The price holds for the files shown.** The form carries a fingerprint of the basket's keys. The server compares it with the open basket before it requests anything, so a file added in another tab is never requested without its price being shown. The days travel with the form too: they are the days of the price shown, whatever is typed in the days field.
- **A file counts once, at its furthest step**: a file downloaded and verified stays "Downloaded" when its restored copy ends later. The steps come from the local records; only "Check with S3 now" and a download ask S3.
- **Again means the basket.** Asking S3 again for ended files costs money, so the button only fills the open basket.
- **The folder to show** is worked out from the download records, never taken from the browser. With files on two drives there is none, and the page says so.

## Risks

- Prices under a cent all read "under $0.01". The parts of the price are one click away.
