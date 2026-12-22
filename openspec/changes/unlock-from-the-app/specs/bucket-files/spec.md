## ADDED Requirements

### Requirement: Removing a lock left behind
IceDepot SHALL remove a lock on the person's demand only when it is still the one they were shown, by writing `icedepot.json` again without it and with the rest unchanged. When that lock was renewed since, or another run has taken a new one, or the lock belongs to work of the same process, it SHALL stay, and IceDepot SHALL say which of these it is.

#### Scenario: The other computer is still working
- **WHEN** the person was shown the lock of `laptop`, `laptop` renews it, and the person then confirms
- **THEN** the lock stays, and IceDepot says it was renewed, so IceDepot is still working there

#### Scenario: A new run
- **WHEN** another run has taken a new lock since the page was shown
- **THEN** that lock stays, and the page shows it instead

### Requirement: Computer names from the bucket
A computer's name read from `icedepot.json` SHALL be kept to at most 63 letters, digits, spaces, dots, hyphens and underscores before IceDepot shows or prints it.

#### Scenario: Name with terminal codes
- **WHEN** the name in the lock holds escape characters
- **THEN** `icedepot status` and the pages show it without them

### Requirement: Unlock page
The local web interface SHALL have a page that shows the computer that holds the lock, since when, when it was last renewed and when it clears by itself, and that says what happens when IceDepot is still working on that computer. It SHALL remove the lock only after the person ticks a box saying that it is not. For the lock of this app's own work, an expired lock or no lock, it SHALL say so and offer nothing to remove.

#### Scenario: A run that was stopped
- **WHEN** IceDepot was stopped during an upload and started again, and the person ticks the box and presses "Remove the lock"
- **THEN** the lock is gone, and an archive can start

#### Scenario: Box not ticked
- **WHEN** the form is sent without the box
- **THEN** the lock stays, and the page says to tick the box

#### Scenario: This app is uploading
- **WHEN** the person opens the page while this app uploads
- **THEN** the page says this IceDepot holds the lock for its work, without a button to remove it
