# background-service Specification

## Purpose

Defines the background service on macOS: a LaunchAgent that runs `icedepot serve --background` now and at each login, the `icedepot service` commands that install, open, check and remove it, and the refusal on other systems.

## Requirements

### Requirement: Install the background service on macOS
On macOS, `icedepot service install` SHALL write IceDepot's own LaunchAgent file `~/Library/LaunchAgents/icedepot.server.plist` and load it for the user with `launchctl`, after unloading an earlier IceDepot service. The LaunchAgent SHALL run `serve --background` with the Python that runs this IceDepot, at once and at each login, start it again only when it stops on an error, and send its output to `logs/server.log` in the app data folder. It SHALL say where the file is and how to open the page.

#### Scenario: Install
- **WHEN** the user runs `icedepot service install` on macOS
- **THEN** the LaunchAgent file runs `<python> -m icedepot serve --background` with RunAtLoad, `launchctl bootstrap` loads it for the user, and the command says to run `icedepot service open`

#### Scenario: Install again
- **WHEN** the service is already installed and the user runs `icedepot service install`
- **THEN** the running service is unloaded, the file is written again, and it is loaded again

### Requirement: Background serve
`icedepot serve --background` SHALL open no browser and print no link. It SHALL write its one-time link to `server-link.txt` in the app data folder, readable and writable by the user only, and write it empty when it stops.

#### Scenario: Link file
- **WHEN** the server starts with `--background`
- **THEN** `server-link.txt` holds the launch link, its permissions are 0600 on macOS and Linux, and the output does not hold the token

### Requirement: Open, status and uninstall
`icedepot service open` SHALL open the saved link in the browser, or say that the service is not running when the file is missing or empty. `icedepot service status` SHALL say whether the LaunchAgent file exists and whether `launchctl` reports it loaded. `icedepot service uninstall` SHALL unload the service and remove IceDepot's own LaunchAgent file, and SHALL remove no other file.

#### Scenario: Uninstall
- **WHEN** the user runs `icedepot service uninstall`
- **THEN** `launchctl bootout` unloads it, the LaunchAgent file is gone, and nothing else is removed

#### Scenario: Open without the service
- **WHEN** the user runs `icedepot service open` and no link is saved
- **THEN** it exits with a non-zero status and says to run `icedepot service install`

### Requirement: Other systems
On Linux and other systems, `icedepot service install`, `uninstall`, `status` and `open` SHALL exit with a non-zero status and say that the background service is for macOS and Windows and to keep `icedepot serve` running in a terminal, and change nothing.

#### Scenario: Windows
- **WHEN** the user runs `icedepot service install` on Windows
- **THEN** it is not refused: it installs the scheduled task

#### Scenario: Linux
- **WHEN** the user runs `icedepot service install` on Linux
- **THEN** it exits with a non-zero status, says the service is for macOS and Windows, and writes nothing

### Requirement: Install the background service on Windows
On Windows, `icedepot service install` SHALL write the task file `icedepot-task.xml` (UTF-16) in the app data folder, stop an earlier IceDepot task, register IceDepot's own scheduled task `IceDepot Server` from that file with `schtasks /Create /F`, and start it with `schtasks /Run`. When Windows refuses, the command SHALL exit with a non-zero status, say why, and suggest `icedepot serve` in a terminal.

#### Scenario: Install
- **WHEN** the user runs `icedepot service install` on Windows
- **THEN** `schtasks` registers `IceDepot Server` from the task file and starts it, and the command says to run `icedepot service open`

#### Scenario: Refused
- **WHEN** `schtasks /Create` fails
- **THEN** the command exits with a non-zero status, shows Windows' message, and does not try to start the task

### Requirement: The Windows scheduled task
The task SHALL run `-m icedepot serve --background` with the `pythonw.exe` beside the Python that runs this IceDepot (that Python when there is none), at the user's logon, as that user with the lowest rights, with no time limit, not twice at once, not stopped on battery, and again after a failure, 3 times a minute apart. A non-default app data folder SHALL be passed with `--data-dir`.

#### Scenario: Task file
- **WHEN** the task file is written for `C:\venv\Scripts\python.exe`
- **THEN** it runs `C:\venv\Scripts\pythonw.exe -m icedepot serve --background` on a logon trigger for the user, with `ExecutionTimeLimit` `PT0S`

### Requirement: Status and uninstall on Windows
On Windows, `icedepot service status` SHALL say the service is installed when `schtasks /Query` finds the task, and running when `Get-ScheduledTask` reports it `Running`. `icedepot service uninstall` SHALL stop the task and delete IceDepot's own task with `schtasks /Delete /F`, SHALL remove no file, and SHALL say when no task was installed.

#### Scenario: Uninstall
- **WHEN** the user runs `icedepot service uninstall` on Windows with the task installed
- **THEN** the task is stopped and deleted, and no file is removed

#### Scenario: Ready but not running
- **WHEN** the task exists and its state is `Ready`
- **THEN** status says it is installed but not running

### Requirement: Background serve with no console
`icedepot serve --background` SHALL accept a hidden `--data-dir` option that sets the app data folder for that run. When it runs with no console (`pythonw`), its output SHALL go to `logs/server.log` in the app data folder.

#### Scenario: Data folder from the task
- **WHEN** the task starts `serve --background --data-dir D:\IceDepot`
- **THEN** the link file is written in `D:\IceDepot`

### Requirement: No console windows on Windows
On Windows, IceDepot SHALL start console programs (ffmpeg, ffprobe, PowerShell, schtasks) without a console window, so none opens while the background service works.

#### Scenario: Video thumbnail in the background
- **WHEN** the background service makes a video thumbnail with ffmpeg on Windows
- **THEN** no window opens

### Requirement: The service has time to stop
The LaunchAgent SHALL give IceDepot 90 seconds to stop. Before it loads the service again or removes it, `icedepot service` SHALL wait until the running one has ended, for 90 seconds at most.

#### Scenario: Install again during an upload
- **WHEN** the user runs `icedepot service install` while the service uploads a file
- **THEN** the file is ended, the lock is given back, the old service ends, and then the new one is loaded
