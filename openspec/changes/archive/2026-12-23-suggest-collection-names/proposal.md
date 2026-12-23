# Proposal

## Why

The archive form folds the collection name away under "Name and previews", so it is easy to miss. The field is also a blank box: to add a folder to a collection that exists, the user must remember its name and type it exactly, and a small difference makes a second collection.

## What Changes

- "Name and previews" is open when the page opens. It can still be folded.
- The collection name field suggests the collections that exist, in a list that narrows as the user types. Pick one to add the files to it, or type a new name.
- The list has every collection of the archive, whether its name was typed or came from its folder, and the names the folders under review will get, so two folders added one after the other can go to the same collection.

## Decisions

- The list is the browser's own (`<datalist>`): it works with the keyboard, with screen readers and without JavaScript, and needs no script of ours.
- Names come from the local catalog, for the last archived bucket, as on the other pages. No AWS call. When the catalog cannot be read, the form opens without them.
- A name that the plan would refuse is not offered.
- What a name does is unchanged: an empty field still means the folder's name, and a file whose place in the collection is taken by another content still gets ` (2)`.

## Not in this change

- No terminal command: `--collection` already takes any name, and `icedepot folders` lists the collections.

## Impact

- `core/browse.py`, `web/archive.py`, `web/review_list.py`, `archive.html`, `icedepot.css`. No new dependency.
