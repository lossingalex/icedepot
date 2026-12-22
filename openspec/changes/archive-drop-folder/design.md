# Design

## Context

A browser gives a page the name of a dropped folder and the names inside it, never its path. IceDepot needs the real path: it reads the files there, and the safe-to-delete report names them.

## Decisions

- **The path comes from macOS.** The system keeps what was dragged last on its drag pasteboard, also after the drop, and any program of the same user can read it. IceDepot reads it with `osascript` (fixed script, no shell), as it already does for the Finder dialogs. Finder may name a file by its number: `filePathURL` turns that into a path.
- **The names must agree.** The page sends the names it was given: of each dropped item, and of what is directly inside a folder (the first 2,000). They must be as many as on the pasteboard, with the same names, and the real folder must hold every name the browser saw. This refuses an older drag, and a browser on another computer that reaches IceDepot through a tunnel.
- **No guess.** Any difference means that nothing is chosen, and the page says so. The form shows the full path before the review, and nothing is uploaded before the price is confirmed.
- **Finder aliases are refused** with advice to drop the original: an alias is a small file of its own, and archiving it would look like archiving the folder. Links to folders, such as the shortcuts of Google Drive for desktop, keep working.

## Alternatives

- Search the disk or Spotlight for a folder of that name: slow, incomplete for cloud folders, and often several match.
- Upload the files through the browser: IceDepot would no longer know which local files are safe to delete.
- Ask the Finder for its selection: needs the permission to control the Finder, and the selection may be something else.

## Risks

- A future macOS may ask before a program reads the drag pasteboard, or empty it after the drop. Then the page asks to choose the folder another way. A test on a real Mac covers the reading.
