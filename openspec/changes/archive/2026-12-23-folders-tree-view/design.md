# Design

## The tree is on the server

The page is drawn with the chosen folder and every folder above it already open, so it works without JavaScript: each name is a link, and each link opens its own branch. With JavaScript, an arrow asks `GET /browse/tree` for the folders of one branch, once, and puts them in place (htmx, already in the app). A branch is a `<details>` element, so the keyboard and screen readers work without a script of our own.

Only the open branches are read. A catalog of 100,000 files would otherwise send thousands of folders with every page.

## One tree for the whole archive

The tree starts at the collections, not at the current folder. Going from one place to another is then one click, and a later move can reach any folder.

## Keeping the display

The switch is two links with `view=thumbnails` or `view=tree`. The answer to such a link sets a cookie (`HttpOnly`, `SameSite=Strict`, one year), and pages without `view` follow it. It holds one of two words and anything else counts as thumbnails. Addresses of folders stay as they are.

## The header is shared

`_page_head.html` is the header of the archive page's reading view, made in its own change. The first page of Folders has nothing above it, so it keeps a plain title with the switch beside it.
