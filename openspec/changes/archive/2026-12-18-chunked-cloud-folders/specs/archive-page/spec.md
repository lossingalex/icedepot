# Spec Delta

## ADDED Requirements

### Requirement: Chunked mode hint on the page
When the cloud-only files of the chosen folder do not fit on the disk, the archive page SHALL fail without reading any file, as before, and SHALL say that `icedepot archive FOLDER --chunked` in a terminal archives the folder a few GB at a time, waiting between chunks while the user frees space.

#### Scenario: Folder too large for the disk
- **WHEN** the user plans a folder whose cloud-only files need more free space than the disk has
- **THEN** the page shows the space needed and free, and the line about `--chunked`
