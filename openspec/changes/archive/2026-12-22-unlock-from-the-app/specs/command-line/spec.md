## MODIFIED Requirements

### Requirement: Unlock command
`icedepot unlock` SHALL show the lock in `icedepot.json` and, after the user confirms (`--yes` skips the question), write the file again without the lock. When the lock changed between the question and the answer, it SHALL change nothing, say why and exit with 1. With no lock it SHALL say so and exit with 0. When the file is unreadable, it SHALL offer to replace it with a new one. When its layout is newer, it SHALL change nothing and exit with 1.

#### Scenario: Stale lock removed
- **WHEN** a lock held by `laptop` is in `icedepot.json` and the user runs `icedepot unlock` and answers yes
- **THEN** `icedepot.json` has no lock, its catalog generation is unchanged, and the command exits with 0

#### Scenario: User says no
- **WHEN** the user answers no
- **THEN** `icedepot.json` is unchanged and the command exits with 1

#### Scenario: Renewed before the answer
- **WHEN** `laptop` renews its lock while the question is on the screen, and the user answers yes
- **THEN** the lock stays, and the command says IceDepot is still working on `laptop` and exits with 1

## ADDED Requirements

### Requirement: Lock in the status
`icedepot status` SHALL name the computer that holds the archive lock, since when and until when, while the lock has not expired. A lock alone SHALL NOT change the exit status.

#### Scenario: Another computer is archiving
- **WHEN** `laptop` holds the lock and the user runs `icedepot status`
- **THEN** the output names `laptop` and the command exits with 0 when the bucket is healthy
