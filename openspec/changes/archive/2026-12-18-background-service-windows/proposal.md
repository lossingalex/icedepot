# Proposal

## Why

SPEC 4.1 and 12 plan the background mode as a macOS LaunchAgent and a Windows scheduled task. The LaunchAgent shipped in M5; the scheduled task was left for M6 (Windows parity). On Windows, uploads started on the archive page still stop when the terminal closes.

## What Changes

- **`icedepot service install` on Windows** registers IceDepot's own scheduled task, `IceDepot Server`, in the root folder of the Task Scheduler, with `schtasks /Create /XML`, then starts it. The task runs `pythonw.exe -m icedepot serve --background` (the `pythonw.exe` beside the Python that runs this IceDepot, so no console window stays open; the same Python when there is none) at the user's logon, as that user, with the lowest rights, no time limit, not twice at once, not stopped on battery, and again after a failure (3 times, a minute apart). The task file, `icedepot-task.xml`, is written in the app data folder in UTF-16 and kept there. Running install again stops the running task and replaces it.
- A task cannot set environment variables, so a non-default app data folder (`ICEDEPOT_DATA_DIR`) is passed with a new hidden option, `serve --data-dir`.
- **`serve --background` with no console** (`pythonw`) writes its output to `logs/server.log` in the app data folder.
- **`service status` on Windows** says the task is installed when `schtasks /Query` finds it, and running when PowerShell's `Get-ScheduledTask` reports `Running`. **`service uninstall`** stops the task and deletes IceDepot's own task with `schtasks /Delete`; it removes no file. **`service open`** is unchanged.
- On Linux the commands still refuse, now saying the service is for macOS and Windows.

### Out of scope

A tray icon, starting uploads on a schedule, and uploads started from a terminal (`icedepot archive` still runs in the foreground). When IceDepot runs through `uvx`, its Python lives in uv's cache: `uv cache clean` breaks the task until `icedepot service install` is run again; README says so.

## Capabilities

### Modified Capabilities

- `background-service`: the Windows scheduled task, `--data-dir`, the log file with no console, and the Linux refusal.

## Impact

- `core/service.py` (Windows task, `schtasks` and PowerShell injected), `cli/main.py` (`serve --data-dir`, output to the log with no console, command texts).
- Tests with fake `schtasks` and PowerShell on every system. README and CHANGELOG.
- No new dependency. Safety rules unchanged: no user file is written or removed; the only thing uninstall removes on Windows is IceDepot's own scheduled task.
- Not tried on a real Windows computer: the task is never registered in tests (CI runners included). Windows may ask for administrator rights to add a logon task on some managed computers; install then says Windows refused and to run `icedepot serve` in a terminal.
