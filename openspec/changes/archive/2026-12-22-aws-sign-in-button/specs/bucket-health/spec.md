# bucket-health Delta

## MODIFIED Requirements

### Requirement: Health page
The local web interface SHALL have a health page at `/health` that joins, in this order, the sign-in (user, account, region, MFA, sign-in duration), the bucket checks, the catalog sync and the audit, with a button to check again. It SHALL open without waiting for AWS, and fill in the sign-in and the bucket checks as their answers come, as the overview does. The button to check again SHALL always ask AWS. Without a usable sign-in it SHALL say what to do instead.

#### Scenario: Everything in one place
- **WHEN** the person is signed in and opens `/health`
- **THEN** the page shows who is signed in, every bucket check, the catalog sync with its button and the audit with its button

#### Scenario: Slow connection
- **WHEN** the person opens `/health` and AWS has not answered yet
- **THEN** the page shows the catalog and the last audit, and says that the sign-in and the bucket are being checked

#### Scenario: Not signed in
- **WHEN** no session is found
- **THEN** the page links to the sign-in page and to the setup page, and no check
