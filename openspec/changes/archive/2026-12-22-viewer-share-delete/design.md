## Context

See the proposal. The share and delete logic does not change; this is about where they show.

## Decisions

- **One address, two answers.** `/file`, `/share`, `/delete` and `/restore/add` give a whole page, or only its inner part when the request carries `HX-Request: true`. The CSRF token, the typed word and all checks run before that choice, so the part is never a way around them.
- **The panel is emptied before the next file loads**, so its buttons never act on the file shown before. The delete sheet names and shows its file again.
- **Errors show where the person is.** htmx is set to put 4xx and 5xx answers in the sheet, since they hold the fixed text that explains them. A refused session (403) shows that the page has to be loaded again.
- **After a delete the page behind loads again** when the sheet closes. It does not when nothing changed.
- **The viewer is dark in both themes.** Its colors are the dark theme's; a test keeps the two lists equal.
- **First choice when sharing**: the original only when the local restore records say its copy is ready, else the preview. Both stay on offer, since another computer may have restored the file.

## Risks

- An object's number can change after a sync on this computer. An open tab can then show "not in the archive" or, rarely, another file; the delete sheet shows the file it will delete before the word is typed.
