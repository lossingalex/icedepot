# Proposal

## Why

Archiving a large folder takes hours: reading every file to hash it, then uploading it. If the computer goes to sleep on its own, the run stops halfway. `docs/SPEC.md` lists "Keep the computer awake while jobs run" as a Must for v1 (4.1: `caffeinate` on macOS, `SetThreadExecutionState` on Windows) and keep-awake is in the M1 scope (14). The risk table (15) names "Uploads stop when the terminal or laptop sleeps". This change is that piece.

## What Changes

- **Keep-awake in core.** A new core function keeps the computer from going to sleep on its own while a block of work runs, and lets it sleep again when the block ends, on success, on error and on Ctrl+C.
  - macOS: runs the system's `/usr/bin/caffeinate -i -m -w <IceDepot's process id>`, and stops it at the end. `-w` makes `caffeinate` end by itself if IceDepot is killed, so a crash never leaves the computer awake.
  - Windows: calls `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`, and `SetThreadExecutionState(ES_CONTINUOUS)` at the end.
  - Other systems (Linux): not available; the work runs as before.
  - Only idle sleep is prevented. The screen can still turn off, and closing a laptop's lid can still put it to sleep. Nothing is changed in the system's settings.
  - It never stops the work: when keep-awake cannot be turned on, the work runs anyway and the caller is told why.
- **Command line.** `icedepot archive` (hashing, then the uploads), `icedepot archive --dry-run` (hashing), `icedepot scan --hash` and `icedepot rebuild-catalog` keep the computer awake while they work. The computer is not kept awake while IceDepot waits for the user's answer to the confirmation question. The output says once that the computer is kept awake, or that it cannot be on this system and to run the same command again if it goes to sleep.

## Not in this piece

- A web page that runs jobs. The archive web page will use the same core function, entered in the thread that runs the job (Windows ties the setting to that thread).
- Background mode, pause and resume (v0.4, SPEC 4.1).
- Keeping a laptop awake with its lid closed, or changing power settings.

## Capabilities

### New Capabilities
- `keep-awake`: what is kept awake, how on each system, when it ends, and what happens when it cannot be turned on.

### Modified Capabilities
- `command-line`: which commands keep the computer awake, and what they print about it.

## Impact

- New `src/icedepot/core/awake.py`; changes to `src/icedepot/cli/main.py`, `tests/conftest.py` and `README.md`. Unit tests use fake processes and a fake Windows call; one test runs the real `caffeinate` on macOS and one the real call on Windows, so CI checks both systems.
- No new dependency: `caffeinate` ships with macOS and `SetThreadExecutionState` is called through Python's own `ctypes`.
- Safety rules: rule 2 holds (no local file is read differently, deleted or moved). Rules 3 and 4 hold (no AWS change). Rule 5 holds: no network call.
- `docs/SPEC.md` is not changed: this follows 4.1 as written.
