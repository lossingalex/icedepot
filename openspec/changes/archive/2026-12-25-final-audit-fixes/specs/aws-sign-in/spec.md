## ADDED Requirements

### Requirement: A connection that ends at any moment
When the line to AWS ends or AWS does not answer in time at any step of the sign-in, or the answer is not one of AWS (such as the page of a hotel network), IceDepot SHALL report that AWS cannot be reached. No page SHALL answer with a bare error for it, and no command SHALL print a stack trace.

#### Scenario: Line lost while asking for the role
- **WHEN** the identity was read and the connection is closed while the role is asked for
- **THEN** the pages and `icedepot status` say that AWS cannot be reached

#### Scenario: Hotel network
- **WHEN** the network answers with its own web page instead of AWS
- **THEN** IceDepot says that AWS cannot be reached
