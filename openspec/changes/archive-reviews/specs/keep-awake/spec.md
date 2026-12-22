## ADDED Requirements

### Requirement: Keep-awake inside keep-awake
A block inside another one of the same thread SHALL change nothing: it SHALL report what the outer one reported, and the computer SHALL be kept awake until the outer block ends.

#### Scenario: A queue of folders
- **WHEN** a block around all folders holds and the block of one folder ends
- **THEN** the computer is still kept awake, and can sleep again when the block around all folders ends
