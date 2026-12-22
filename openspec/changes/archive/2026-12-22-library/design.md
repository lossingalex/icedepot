## Decisions

- **One query for the counts.** `search.outline` groups the files found by type and month in one pass (about 0.1 s for 100,000 files), and gives the type filters, the month totals, the year links and the size. The type filter itself is left out of the type counts, so the other types keep their number.
- **Years are links to a page and a place on it.** The page is worked out from the number of files in the months before, so they work without JavaScript and keep the search.
- **Months are shown only when the order is by date.** By size, by name or best match, the grid is one list with names.
- **States come from the local restore records**, as they do on the restore page. A restored copy past its end shows nothing: the file is archived again. The word Archived is not written on every picture, since it is true for all of them.
- **The bar shows when something is ticked** by a style rule, so it also works without JavaScript. The script adds the count, Select month and Shift.
- **"Add all" is offered only for a search or filter** with no more files than a basket holds, so that one press never asks for the whole archive.
- **Old addresses** answer with a permanent redirect to an address on this server only.
