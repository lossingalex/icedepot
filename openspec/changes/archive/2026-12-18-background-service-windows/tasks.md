# Tasks

## 1. Core

- [x] 1.1 `core/service.py`: scheduled task file, install, uninstall and status on Windows, with `schtasks` and PowerShell injected
- [x] 1.2 Log file for a server with no console

## 2. Command line

- [x] 2.1 `icedepot service install|uninstall|status|open` on macOS and Windows; Linux refused
- [x] 2.2 Hidden `serve --data-dir` for the task

## 3. Tests and docs

- [x] 3.1 Tests with fake `schtasks` and PowerShell, temporary folders
- [x] 3.2 README and CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
