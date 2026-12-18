# Tasks

## 1. Core

- [x] 1.1 `core/pacing.py`: `Pacer` (pause, resume, `wait`, `spend`, speed limit in Mbit/s with its range) and a paced body reader that supports seek and length for retries
- [x] 1.2 `storage.upload`: paced bodies for single and part uploads, wait while paused before each part
- [x] 1.3 `archive.carry_out`: wait while paused before each file, then check the stop
- [x] 1.4 `ArchiveJob`: pause, resume, speed limit, `paused` and the limit in its state; stop resumes first

## 2. Command line and page

- [x] 2.1 `icedepot archive --speed-limit`, Enter to pause and resume in a terminal
- [x] 2.2 Archive page: Pause and Resume buttons, paused status, speed limit form on confirm and during upload

## 3. Tests and docs

- [x] 3.1 Tests: pacer with a fake clock, paced upload in moto, pause between parts, job and page routes, CLI option
- [x] 3.2 README and CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
