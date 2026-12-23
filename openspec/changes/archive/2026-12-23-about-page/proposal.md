# Proposal

## Why

IceDepot handles people's only copies of their files, and its pages say nothing about warranty, about who is responsible when something goes wrong, or about where to give feedback. That is only in the README, which a person who uses the pages may never open.

Showing it is usual for this kind of tool:

- [FreeFileSync](https://freefilesync.org/terms.php) says "as is", without any warranty, and "not liable for any data loss or damages".
- [Duplicati](https://docs.duplicati.com/duplicati-programs/license/license-agreement) has the same two points in its license.
- [Immich](https://docs.immich.app/administration/backup-and-restore) tells its users to keep a backup of their own.
- Syncthing has an About window with the version and the license, and [GNOME's guide](https://wiki.gnome.org/Design/OS/AboutDialogs) for such windows asks for the version, the license and the warranty, with a link to report an issue as an option.

## What Changes

- A new page, **About IceDepot**, with a friendly notice in plain words: use at your own risk, no warranty, no responsibility for lost files, and the advice to keep another copy. It sums up sections 7 and 8 of the Apache License 2.0, adds no term to them, and says that the license is what counts.
- The page asks for ideas and bug reports on the project's GitHub page, and says that they are public.
- It shows the version, the status, the license, the source code, and that IceDepot is not affiliated with Amazon Web Services.
- The version at the bottom of the menu becomes the link to it. The last line of the overview says "without warranty" and links to it too, which is the way there on a phone and what a person sees at the first start.

## Not in this change

- No box to accept before the first use. The license applies without one, and one more click to dismiss would not be read.
- No terminal command: the README and the license come with the package, and the page holds only text and links.
- No change to the license or to the README's disclaimer.

## Impact

- `web/app.py`, a new `web/about.py` and template, `base.html`, `home.html` and the style sheet. No new dependency, no AWS call of the page's own (the frame around it may read the archive lock in the background, as on every page), and no request to GitHub: the links open only when pressed.
