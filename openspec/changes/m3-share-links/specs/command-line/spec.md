## ADDED Requirements

### Requirement: Share command
`icedepot share KEY [--hours N] [--preview]` SHALL make a share link to the archived file at that bucket key (specs/share-links): the file itself by default, its preview with `--preview`, lasting `--hours` (1 to 12, default 12). It SHALL print the link once, when it ends in the computer's local time, why it ends sooner than asked when it does, and the download cost reminder, and SHALL exit 1 with the reason when no link can be made. It SHALL never request a restore.

#### Scenario: Restored file
- **WHEN** `icedepot share data/trips/IMG_1.jpg --hours 3` runs for a restored file
- **THEN** it prints the link and that it works for about 3 hours

#### Scenario: Not restored
- **WHEN** the file has no restored copy
- **THEN** it exits 1, prints no link and says to restore it first
