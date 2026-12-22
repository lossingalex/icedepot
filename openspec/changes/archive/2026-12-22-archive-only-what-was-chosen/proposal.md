# Archive only what was chosen

## Why

Two places could turn a choice of a few files into a whole folder. Unticking every chosen file and asking for the plan planned the folder that holds them. And the overview's link for an upload that ended early opened the form with the whole folder, also when the run was for a few files. The review step showed both before anything was uploaded, but neither is what the person chose.

The pages also check whether folders named in the catalog are on this computer. That check already skipped network shares; a few other forms of path can name another computer too.

## What Changes

- With every chosen file unticked, the form is shown again and asks to tick at least one file or to archive the whole folder.
- The line for an upload that ended early names the folder and says to archive the same folder or files again. It opens the archive page without choosing the folder.
- Only plain local paths are looked at: on Windows, paths that start with a drive letter; on macOS and Linux, not the folders where the system connects to other computers (`/net`, `/Network`).

## Impact

- Specs: `archive-page`, `home-page`
- Code: `web/archive.py`, `web/overview.py`, `archive.html`
