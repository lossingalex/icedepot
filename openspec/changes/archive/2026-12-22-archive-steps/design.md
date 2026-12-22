## Context

See the proposal. The run itself (`core/archive_job.py`) stays as it is: this change adds what the page needs to show it.

## Decisions

- **Time left** is the bytes left at the average speed of this upload, without the pauses. An average moves less than the last seconds' speed. Nothing is said in the first 10 seconds or before 1% is sent, when the guess would jump about.
- **Bytes inside a file** come from the pacer, which every request body already goes through. Bytes sent again after a network error would count twice, so the sum never passes the size of the current plan, and it is set right at the end of each file.
- **htmx replaces one element** with `/archive/run/live`. The request names the step the page shows; when the run is at another step, the answer asks for a full reload instead (`HX-Refresh`), so buttons and text always fit the step. `allowEval` and `allowScriptTags` are off and the Content Security Policy does not change.
- **Without JavaScript**, the reload every 2 seconds is inside `noscript`.
- **Show in Finder** takes no path from the browser: the folder is the run's own. On macOS `/usr/bin/open -R` selects the folder; on Windows the folder is opened as a double click does, and only when it is a folder, so no program is started.
- **Folders archived before** come from the local catalog, which a sync fills from other computers too. Only full local paths are looked at: looking at a network path would connect to the computer it names.

## Risks

- The time left is wrong when the line's speed changes much. It is rounded and called "about".
