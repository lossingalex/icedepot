## ADDED Requirements

### Requirement: Spread over types and months
For any search the core SHALL give the number of files of each type, leaving out the search's own type filter, the number of files found in each month, newest first, and the size of all files found. A search SHALL also take a list of object keys to look in.

#### Scenario: Type chosen
- **WHEN** a search finds 2 photos and 1 video and the type is set to video
- **THEN** the types still count 2 photos and 1 video, and the months count only the video
