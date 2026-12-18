# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Other systems
On Linux and other systems, `icedepot service install`, `uninstall`, `status` and `open` SHALL exit with a non-zero status and say that the background service is for macOS and Windows and to keep `icedepot serve` running in a terminal, and change nothing.

#### Scenario: Windows
- **WHEN** the user runs `icedepot service install` on Windows
- **THEN** it is not refused: it installs the scheduled task

#### Scenario: Linux
- **WHEN** the user runs `icedepot service install` on Linux
- **THEN** it exits with a non-zero status, says the service is for macOS and Windows, and writes nothing
