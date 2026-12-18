# Tasks

## 1. Core

- [x] 1.1 `core/service.py`: LaunchAgent content, install, uninstall, status, link file write and read, with `launchctl` and paths injected
- [x] 1.2 `__main__.py` so `python -m icedepot` runs the command line

## 2. Command line

- [x] 2.1 `icedepot serve --background`: no browser, link saved to the link file, emptied at stop
- [x] 2.2 `icedepot service install|uninstall|status|open`, refused with a message off macOS
- [x] 2.3 Safety test exception for the LaunchAgent file only

## 3. Tests and docs

- [x] 3.1 Tests with a fake `launchctl` and temporary folders
- [x] 3.2 README and CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
