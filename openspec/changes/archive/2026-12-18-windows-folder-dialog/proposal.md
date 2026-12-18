## Why

On macOS the archive page opens the Finder's folder dialog, but on Windows the only ways to pick a folder are typing its path or IceDepot's own folder browser, and that browser cannot leave the drive it starts on. Windows users should get the same choices as Mac users.

## What Changes

- On Windows the archive page shows a **Choose a folder** button that opens Windows' own folder dialog (PowerShell with `System.Windows.Forms.FolderBrowserDialog`, fixed arguments, no shell, read back as UTF-8) and puts the chosen folder in the form. Cancelling leaves the form as it was.
- On Windows the folder browser lists the computer's drives (`C:\`, `D:\`...), so another drive can be opened.
- Linux keeps the typed path and the folder browser only.
- No new dependency: the dialog uses PowerShell and .NET, which come with Windows, and the drive list uses `ctypes` from the standard library.

## Impact

- `src/icedepot/web/archive.py`, `web/app.py`, `web/templates/archive.html`, `web/templates/browse.html`.
- Tests in `tests/unit/web/test_archive_page.py`.
- README and CHANGELOG.
