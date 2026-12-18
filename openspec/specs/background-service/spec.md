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
On Windows and Linux, `icedepot service install`, `uninstall`, `status` and `open` SHALL exit with a non-zero status and say that the background service is for macOS for now and to keep `icedepot serve` running in a terminal, and change nothing.

#### Scenario: Windows
- **WHEN** the user runs `icedepot service install` on Windows
- **THEN** it exits with a non-zero status, says the service is for macOS for now, and writes nothing
