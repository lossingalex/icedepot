## MODIFIED Requirements

### Requirement: The plan uses a synced catalog
Before making the plan, `icedepot delete` SHALL sync the catalog with the bucket, as `icedepot archive` does. When the sync fails or is left for later, it SHALL say so and when the catalog last matched the bucket, and go on. The delete page SHALL say when the catalog last matched the bucket, in local time and in words, and that Sync now on the health page brings in changes made on other computers.

#### Scenario: Path recorded on another computer
- **WHEN** another computer recorded a second path for the content of `data/photos/a.jpg` and saved its catalog, and the person runs `icedepot delete data/photos/a.jpg`
- **THEN** the plan lists that second path

#### Scenario: Sync fails
- **WHEN** the sync before the plan fails
- **THEN** IceDepot says the catalog was not synced and when it last matched the bucket, then shows the plan

#### Scenario: Last sync on the delete page
- **WHEN** the catalog last matched the bucket at 14:35 UTC today, the computer's zone is seven hours ahead, and the person opens the delete page
- **THEN** the page says "today, 21:35"
