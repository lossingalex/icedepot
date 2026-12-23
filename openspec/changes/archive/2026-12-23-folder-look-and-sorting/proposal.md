# Proposal

## Why

On the Folders page it is hard to see at once what is a folder and what is a file. In the Thumbnails display a folder is a large picture, like a photo. In the Tree display its line has the same small icon size and weight as a file. The list on the right cannot be sorted, so the largest or the newest things are hard to find.

## What Changes

- A folder looks like a folder everywhere on the page: a small folder icon with a picture of its files in it, its name beside it. A folder with no picture is an empty-looking folder icon.
- **Thumbnails**: the folders and the files are two parts with a title each, "Folders" and "Files", that a click closes and opens. What is closed stays closed in the next folder that holds both. Files are larger tiles, shown whole instead of cut to a square, with their name, type and date below.
- **Tree**: the tree on the left stays as it is. The list on the right gets a column for the type, and its titles Name, Type, Date and Size sort it. Folders always come first, then the files. The order is kept for the other folders and later visits.

## Not in this change

- An order for the Thumbnails display: it stays sorted by name. The library sorts pictures by date.
- No terminal option: `icedepot folders` prints the lists by name, `icedepot search --sort` sorts files.
- Empty folders: the next change.

## Impact

- `core/browse.py` and `core/file_icons.py` (orders, the date of a folder, the type in words), `web/browse.py`, the templates of the folder pages, the style sheet, a small script for the titles, three more Lucide icons in the sprite. Only the local catalog is read, and the pictures are the thumbnails shown until now. No new dependency, no AWS call.
