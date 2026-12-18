# Spec Delta

## ADDED Requirements

### Requirement: Apple Photos extra
The optional extra `apple-photos` SHALL install osxphotos on macOS only, and nothing on Windows and Linux. The source SHALL import osxphotos only inside the functions of the Apple Photos import, never at module level.

#### Scenario: Default install
- **WHEN** IceDepot is installed without extras
- **THEN** osxphotos is not installed and every command but the Photos import works
