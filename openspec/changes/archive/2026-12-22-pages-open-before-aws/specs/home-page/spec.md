## ADDED Requirements

### Requirement: Opens before AWS answers
The overview SHALL open without waiting for AWS, with everything the local records hold, and SHALL show that the sign-in and the bucket are being checked. Each of these parts SHALL be filled in by itself when its answer comes. A part that cannot be checked SHALL say so, and one that takes more than 15 seconds SHALL say that AWS takes longer than usual; the rest of the page SHALL stay.

#### Scenario: Slow connection
- **WHEN** the user opens the overview and AWS takes 10 seconds to answer
- **THEN** the page shows the archive's numbers, the last runs and what to do at once, and the sign-in and the bucket line when they are known

#### Scenario: AWS fails half way
- **WHEN** the sign-in is known and the bucket checks fail unexpectedly
- **THEN** the page says that the bucket could not be checked, and keeps the rest

### Requirement: One look at AWS
The overview and the health page SHALL share one look at AWS at a time. An answer with a ready sign-in SHALL be used again for up to a minute; any other answer SHALL NOT be used again when a page is opened.

#### Scenario: Signed in since
- **WHEN** the page said "not signed in" and the user signs in and loads it again
- **THEN** AWS is asked again

## MODIFIED Requirements

### Requirement: Works without JavaScript
The home page SHALL be fully readable with JavaScript turned off, and SHALL include no inline script. With JavaScript off, the page SHALL load itself again once, waiting for the parts that come from AWS.

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** the home page shows what this computer knows, then all its content
