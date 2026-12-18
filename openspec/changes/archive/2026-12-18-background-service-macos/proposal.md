# Proposal

## Why

The archive page's uploads run inside the `icedepot` process in a terminal. Closing the terminal stops them (they carry on at the next start). A large archive runs for days, so keeping a terminal open that long is fragile. SPEC 4.1 plans a background mode for v0.5 (M5): a macOS LaunchAgent and a Windows scheduled task.

## What Changes

- **`icedepot service install`** (macOS): writes IceDepot's own LaunchAgent, `~/Library/LaunchAgents/icedepot.server.plist`, and loads it with `launchctl`. It starts `python -m icedepot serve --background` now and at each login, with the Python that runs this IceDepot, and starts it again if it stops on an error. Its output goes to `logs/server.log` in the app data folder. Running it again replaces IceDepot's own LaunchAgent with the current one.
- **`icedepot serve --background`**: no browser and no link printed; the server writes its one-time link to `server-link.txt` in the app data folder, readable only by the user, and empties it when it stops.
- **`icedepot service open`** opens that link in the browser. **`icedepot service status`** says whether the service is installed and running. **`icedepot service uninstall`** stops it and removes IceDepot's own LaunchAgent file, the one file the safety test lets this module remove.
- On Windows and Linux the commands say the background service is for macOS for now, and to keep `icedepot serve` running in a terminal. The Windows scheduled task stays planned for M6 (Windows), as creating a task that starts at login usually needs administrator rights.
- `python -m icedepot` now works (new `__main__.py`), so the LaunchAgent does not depend on where the `icedepot` script is.

### Out of scope

Windows scheduled task, a menu bar item, starting uploads by schedule, and uploads started from the terminal (`icedepot archive` still runs in the foreground). When IceDepot runs through `uvx`, its Python lives in uv's cache: `uv cache clean` breaks the service until `icedepot service install` is run again; README says so.

## Capabilities

### New Capabilities

- `background-service`: the macOS LaunchAgent, background serve and its link file.

### Modified Capabilities

- `quality-checks`: the no-delete test names the LaunchAgent file as its second exception.

## Impact

- New `src/icedepot/core/service.py`, `src/icedepot/__main__.py`; `cli/main.py` (`serve --background`, `service` commands).
- `tests/unit/test_no_local_deletes.py`: one reviewed exception, `core/service.py` removing its own LaunchAgent file.
- Tests with a fake `launchctl` and a temporary home folder. README, CHANGELOG.
- No new dependency. Safety rules unchanged otherwise: no user file is written or removed.
- Not tried on a real Mac: `launchctl` is faked in tests.
