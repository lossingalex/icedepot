## ADDED Requirements

### Requirement: Video header dates out of range
When a video's movie header holds a creation time that is not a valid date (past the year 9999), IceDepot SHALL treat that date as unknown and SHALL still record the video's other details and make its poster and thumbnail.

#### Scenario: Header date past 9999
- **WHEN** a MOV whose movie header creation time is 2^63 seconds after 1904 is read
- **THEN** its creation date is unknown and its duration, width and height are read
