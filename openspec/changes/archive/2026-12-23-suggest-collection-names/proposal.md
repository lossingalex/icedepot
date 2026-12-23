# Proposal

## Why

The archive form folds the collection name away under "Name and previews", so it is easy to miss. The field is also a blank box: to add a folder to a collection that exists, the user must remember its name and type it exactly, and a small difference makes a second collection.

## What Changes

- "Name and previews" is open when the page opens. It can still be folded.
- The collection name field suggests the collections that exist, in a list that narrows as the user types. Pick one to add the files to it, or type a new name.
- The list has every collection of the archive, whether its name was typed or came from its folder, and the names the folders under review will get, so two folders added one after the other can go to the same collection.

- The name and the preview choices stay in the form while the user chooses a folder: with the system's dialogs, by dropping it, or in IceDepot's folder browser. A cancelled dialog leaves the page alone. Before, they were lost, and the files went to the folder's own name.
- "Archived before" also fills in the collection the folder went to. Before, its new files went to another collection, named after the folder.
- A name that cannot be used is refused in the form, not after the folder was added to the list.

## Decisions

- The list is the browser's own (`<datalist>`): it works with the keyboard, with screen readers and without JavaScript, and needs no script of ours.
- Names come from the local catalog, for the last archived bucket, as on the other pages. No AWS call. When the catalog cannot be read, the form opens without them.
- A name that the plan would refuse is not offered.
- The browser is told not to add the names it remembers (`autocomplete="off"`): a misspelled name would come back as if it were a collection.
- The choices travel in the page's address, as the folder already does, and only what differs from an untouched form.
- The catalog is opened once for the names and the folders archived before, so a busy catalog is waited for once.
- What a name does is unchanged: an empty field still means the folder's name, and a file whose place in the collection is taken by another content still gets ` (2)`.

## Not in this change

- No terminal command: `--collection` already takes any name, and `icedepot folders` lists the collections.

## Impact

- `core/browse.py`, `web/archive.py`, `web/review_list.py`, `archive.html`, `browse.html`, `drop.js`, `icedepot.css`. No new dependency.
