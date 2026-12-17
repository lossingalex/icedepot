## ADDED Requirements

### Requirement: Archive and snapshot take the write lock
`icedepot archive FOLDER` SHALL look at `icedepot.json` before it reads the folder and stop when another run holds the lock, the file is unreadable or its layout is newer. It SHALL take the lock after the user confirms, write the bucket README when needed, and release the lock with the new catalog generation when it ends. `icedepot snapshot` SHALL take the lock before saving and release it after. Both SHALL exit with 1 when the lock is busy. A dry run SHALL NOT read or write `icedepot.json`.

#### Scenario: Busy before hashing
- **WHEN** another computer holds the lock and the user runs `icedepot archive FOLDER`
- **THEN** the folder is not hashed, nothing is uploaded, and the command exits with 1

#### Scenario: Snapshot while another computer archives
- **WHEN** another computer holds the lock and the user runs `icedepot snapshot`
- **THEN** no snapshot is saved and the command exits with 1

### Requirement: Unlock command
`icedepot unlock` SHALL show the lock in `icedepot.json` and, after the user confirms (`--yes` skips the question), write the file again without the lock. With no lock it SHALL say so and exit with 0. When the file is unreadable, it SHALL offer to replace it with a new one. When its layout is newer, it SHALL change nothing and exit with 1.

#### Scenario: Stale lock removed
- **WHEN** a lock held by `laptop` is in `icedepot.json` and the user runs `icedepot unlock` and answers yes
- **THEN** `icedepot.json` has no lock, its catalog generation is unchanged, and the command exits with 0

#### Scenario: User says no
- **WHEN** the user answers no
- **THEN** `icedepot.json` is unchanged and the command exits with 1
