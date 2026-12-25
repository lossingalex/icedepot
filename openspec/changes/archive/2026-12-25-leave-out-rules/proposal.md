# Proposal

## Why

The plan lists "ignore rules and size or type filters, editable in settings" as a Must (SPEC 4.1). Today only the built-in list of system and temporary files exists, and `--ignore` adds names for one run in the terminal. On the web page nobody can say "not the .bak files" or "nothing above 4 GB". The maintainer chose this as the last open feature to build (2026-12-25).

## What Changes

- **Settings** gets a part "Files to leave out of the archive": names (`*.bak`, one on each line), types (photos, videos, music, PDFs and so on), smaller than a size, larger than a size.
- `icedepot settings` shows the same rules and changes them: `--leave-out`, `--keep`, `--leave-out-type`, `--keep-type`, `--smaller-than`, `--larger-than`.
- The rules count for every folder that is archived or reported on, on the page and in the terminal. Files they leave out are not read, not downloaded from a cloud drive and not uploaded. Each one is listed with the rule that left it out.
- `--ignore` stays, and adds to these rules for one run.
- The plan marks four features as dropped until there is a real need: RAW thumbnails; tags, notes, favorites and saved searches; iCloud for Windows as a source; Glacier Instant Retrieval as a choice.

## Decisions

- **A file left out is never called safe because of it.** An archive run reads the files it calls safe and compares their content (chunked mode compares size and date for files archived before). A file left out was not read, so it is never called safe then, nor is its folder, even when an earlier copy is in the archive. `icedepot report` reads no file at all and compares size and date: there, a file left out is looked up like any other.
- **The built-in list stays, and cannot be edited.** `.DS_Store` and the like are of no use in an archive, and the report relies on that list to call a folder safe. The page shows it.
- **File names only, not folder names.** Leaving out whole folders was not asked, and choosing a folder deeper down already does it.
- **Files chosen one by one do not follow the settings.** Who picks a file wants that file. `--ignore` still counts for them, since it is given with them.
- **The Apple Photos import does not follow them either.** It pairs stills, videos and sidecar files; leaving one out would break the pair, and it has its own choices.
- **Only `*` and `?` are special in a name.** `[` stands for itself, since names like `photo [1].jpg` are common. This counts for `--ignore` too.
- **A change of the rules asks again.** The rules are read when a folder is reviewed and again just before its upload. When the files differ because of it, nothing is uploaded and the new review is shown.
- **Settings that cannot be read stop the run.** Going on without the rules would upload, and charge for, files the user wanted to leave out.
- **The type comes from the end of the name,** with the groups of the file icons, so no file has to be opened. The video of a Live Photo is a video.
- **What is in the archive stays there.** Rules never delete anything.

## Not in this change

- Rules for one folder or one collection only, and rules on folder names.
- A count of the files a rule would leave out, before it is saved. The review shows it before anything is uploaded.

## Impact

- New: `core/rules.py`, `core/sizes.py`. Changed: `core/scanner.py`, `core/report.py`, `core/config.py`, `core/archive_job.py`, `core/search.py` (sizes), `cli/main.py`, `cli/photos.py`, `web/settings_page.py`, `web/archive.py`, `web/review_list.py`, three templates, `icedepot.css`. No new dependency, no change to the setup template, no new AWS call.
- `config.toml` gets four keys, written only when a rule is set. A version from before this change ignores the rules, and removes them when it saves its own settings.
