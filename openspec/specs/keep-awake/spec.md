# keep-awake Specification

## Purpose

Defines how IceDepot keeps the computer from going to sleep on its own while long work runs (`caffeinate` on macOS, `SetThreadExecutionState` on Windows), when it lets it sleep again, and that keep-awake never stops the work.

## Requirements

### Requirement: Keep the computer awake while work runs
IceDepot SHALL provide a core function that keeps the computer from going to sleep on its own while a block of work runs, and SHALL let it sleep again when the block ends, whether it ends normally, with an error or with Ctrl+C. It SHALL prevent idle sleep only: the screen can still turn off, and it SHALL NOT change any system setting.

#### Scenario: Block ends normally
- **WHEN** a block of work runs inside keep-awake and finishes
- **THEN** the computer is kept awake during the block and can sleep again after it

#### Scenario: Block raises
- **WHEN** the work inside keep-awake raises an error or the user presses Ctrl+C
- **THEN** keep-awake ends and the error is passed on unchanged

### Requirement: Keep-awake on macOS
On macOS, keep-awake SHALL run `/usr/bin/caffeinate -i -m -w PID` with IceDepot's own process id, with no shell, and SHALL stop it when the block ends, killing it if it has not ended within 5 seconds.

#### Scenario: caffeinate started and stopped
- **WHEN** a block runs inside keep-awake on macOS
- **THEN** `caffeinate -i -m -w` with IceDepot's process id runs during the block and is no longer running after it

#### Scenario: IceDepot killed
- **WHEN** IceDepot's process ends without leaving the block
- **THEN** `caffeinate` ends by itself, because it waits on IceDepot's process id

### Requirement: Keep-awake on Windows
On Windows, keep-awake SHALL call `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` when the block starts and `SetThreadExecutionState(ES_CONTINUOUS)` when it ends, in the same thread.

#### Scenario: Execution state set and cleared
- **WHEN** a block runs inside keep-awake on Windows
- **THEN** the system-required state is set at the start and cleared at the end

### Requirement: Keep-awake never stops the work
On other systems keep-awake SHALL report that it is not available. When it cannot be turned on (`caffeinate` missing or not starting, or the Windows call returning 0), it SHALL report that it failed and why. In both cases the block SHALL run as usual, and keep-awake SHALL NOT raise.

#### Scenario: Linux
- **WHEN** a block runs inside keep-awake on Linux
- **THEN** keep-awake reports it is not available and the block runs

#### Scenario: caffeinate missing
- **WHEN** `/usr/bin/caffeinate` cannot be started on macOS
- **THEN** keep-awake reports it failed with the reason, and the block runs

### Requirement: Keep-awake inside keep-awake
A block inside another one of the same thread SHALL change nothing: it SHALL report what the outer one reported, and the computer SHALL be kept awake until the outer block ends.

#### Scenario: A queue of folders
- **WHEN** a block around all folders holds and the block of one folder ends
- **THEN** the computer is still kept awake, and can sleep again when the block around all folders ends
