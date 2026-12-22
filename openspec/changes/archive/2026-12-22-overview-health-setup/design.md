## Decisions

- **Numbers from the local catalog.** `totals.archive_totals` counts verified files of one bucket in SQL. Shared thumbnails and previews are stored once, so they are counted once. The monthly cost uses the same function as the estimate before an upload.
- **Bars per year, one color.** Length says how many; the numbers and years are written next to each bar, so the chart does not depend on color or on a script. Heights are SVG attributes, since the content security policy allows no inline style.
- **"Safe to delete" comes from the last run of this server only.** A list kept from an earlier day could name files that changed since, so it is not repeated after a restart.
- **An upload that ended early is listed only when its folder is on this computer.** The catalog also names folders of other computers, and network paths are never looked at.
- **The page loads again when a sync ends**, instead of replacing parts of itself: a sync can change every number on it. `/health/live` makes no AWS call.
- **What IceDepot found wins over what the person marked.** A mark helps while IceDepot cannot look (no sign-in yet, or the email, which it never can). Marks are names of phases in `config.toml`, no secret.
- **Days left of a sign-in are not shown.** Only the sign-in file holds them, and IceDepot does not read credentials files itself.
