# Design

## Context

IceDepot runs in the foreground until background mode (v0.4). A long archive run can be stopped by the computer's idle sleep. SPEC 4.1 names the tools: `caffeinate` on macOS and `SetThreadExecutionState` on Windows.

## Decisions

### One context manager in core
`awake.keep_awake()` is a context manager that yields what happened (`on`, `not-available` or `failed`, with a short reason). Callers wrap the long work in it. It never raises: if keep-awake cannot be turned on, the block runs anyway. Leaving the block always ends keep-awake, also on an exception or Ctrl+C. The system, the process starter and the Windows call can be passed in, so tests use fakes.

### macOS: `caffeinate -i -m -w PID`
- `-i` prevents idle system sleep, `-m` idle disk sleep. No `-d`: the screen may turn off. No `-s`: this would only matter on AC power and is not needed.
- `-w PID` with IceDepot's own process id: `caffeinate` exits by itself when IceDepot ends, even if IceDepot is killed and cannot stop it.
- Run by its full path `/usr/bin/caffeinate`, with no shell, standard input and output closed. When the block ends, IceDepot terminates it and waits up to 5 seconds, then kills it.
- Alternative not taken: calling IOKit power assertions through `ctypes`. More code, harder to test, and the SPEC names `caffeinate`.

### Windows: `SetThreadExecutionState`
- `ES_CONTINUOUS | ES_SYSTEM_REQUIRED` at the start, `ES_CONTINUOUS` at the end. A return value of 0 means the call failed. No `ES_DISPLAY_REQUIRED`: the screen may turn off.
- The setting belongs to the calling thread and ends when that thread ends. The command line runs the work in its main thread. A future web page must enter the block in the thread that runs the job.
- Blocks are not nested: leaving an inner block would clear the setting for the outer one.

### Linux and others: not available
The SPEC names no tool for Linux. `systemd-inhibit` would need a helper process that can outlive IceDepot if it is killed. Not done in M1; the user is told and can keep the computer awake themselves.

### Where the command line uses it
- `archive`: around hashing and planning, then again around the uploads, the report and the snapshot. Not around the confirmation question, so a forgotten prompt does not keep a laptop awake all night.
- `archive --dry-run` and `scan --hash`: around hashing.
- `rebuild-catalog`: around reading the bucket.
- One line is printed the first time: kept awake (the screen can still turn off; closing the lid can still put a laptop to sleep), or not available on this system. A failure is always printed, with the reason and the hint to run the same command again if the computer goes to sleep. Keep-awake never changes the exit status.

### Tests
- An autouse fixture makes every test act like a system without keep-awake, so no test keeps the computer awake by accident.
- Unit tests for each system with fakes: start and stop, start failures, the block raising, `caffeinate` already gone, `caffeinate` not stopping on terminate.
- One test runs the real `caffeinate` on macOS (skipped elsewhere) and checks the process starts and is gone after the block. One test makes the real Windows call (skipped elsewhere).
- CLI tests check the lines printed for each state and that the confirmation question is asked outside the block.

## Risks

- A laptop with its lid closed still sleeps. The output says so.
- Corporate power policies can override both tools; the run then stops as before, and running the same command again carries on (archived files are skipped).
