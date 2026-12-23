## MODIFIED Requirements

### Requirement: Photos commands only on macOS with the extra
`icedepot photos albums` and `icedepot photos import` SHALL run only on macOS with the `apple-photos` extra installed. On Windows and Linux they SHALL exit with a non-zero status and say that the Apple Photos import is for macOS. On macOS without the extra they SHALL exit with a non-zero status and give the install line of the user guide, which works while IceDepot is not on PyPI. In both cases they SHALL change nothing.

#### Scenario: Linux
- **WHEN** the user runs `icedepot photos import` on Linux
- **THEN** it exits with a non-zero status, says the import is for macOS, and writes nothing

#### Scenario: Extra missing
- **WHEN** the user runs `icedepot photos albums` on macOS without osxphotos
- **THEN** it exits with a non-zero status and names the `apple-photos` extra, with the install line of the user guide on a line of its own
