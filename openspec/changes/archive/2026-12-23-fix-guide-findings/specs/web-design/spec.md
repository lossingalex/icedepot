## MODIFIED Requirements

### Requirement: Dates in words
Pages SHALL show dates and times in the time zone of the computer, in words such as "today, 21:35" or "Sat 26 Dec". A message kept from an archive run SHALL show them as a local date and time, such as "2026-12-23 21:35", because "today" would not stay true. A capture date SHALL be shown as the camera wrote it.

#### Scenario: Time zone
- **WHEN** something happened at 14:00 UTC today and the computer's zone is seven hours ahead
- **THEN** the page shows "today, 21:00"

#### Scenario: Message of an archive run
- **WHEN** an archive run finds the archive locked by another computer
- **THEN** its message gives since when and until when as local dates and times, not in UTC
