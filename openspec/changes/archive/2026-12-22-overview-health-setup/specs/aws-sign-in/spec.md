## MODIFIED Requirements

### Requirement: Who is signed in
IceDepot SHALL call `sts:GetCallerIdentity` and show the account ID and the signed-in identity's name on the health page and in `icedepot status`.

#### Scenario: Signed in
- **WHEN** a session is found
- **THEN** the health page shows the account ID and the identity name

#### Scenario: Not signed in
- **WHEN** no session is found
- **THEN** the home page says so and shows the `aws login` command and a link to the setup page, and no AWS call fails with a stack trace

### Requirement: Sign-in duration shown
When the signed-in identity is an IAM user, IceDepot SHALL read that user's sign-in duration (`iam:GetLoginProfile` on itself, with the sign-in session, not the role) and show it on the health page and in `icedepot status`: the set duration in days or hours, or "12 hours (AWS's default)" when none is set. When it cannot be read (not an IAM user, no right, an error), nothing about it is shown and nothing fails.

#### Scenario: 90 days
- **WHEN** the IceDepot user's sign-in duration is 7776000 seconds
- **THEN** `icedepot status` and the health page say the sign-in lasts up to 90 days, with no advice

#### Scenario: Cannot be read
- **WHEN** `GetLoginProfile` is refused, or the identity is not an IAM user
- **THEN** nothing about the sign-in duration is shown and the rest of the page and of `icedepot status` is unchanged

#### Scenario: Read with the sign-in session
- **WHEN** IceDepot reads the sign-in duration
- **THEN** it calls `iam:GetLoginProfile` with the sign-in session for the user name in the caller ARN, and never shows a secret

### Requirement: Advice for a short sign-in
When the sign-in duration is shorter than 7 days, the health page and `icedepot status` SHALL say how to make it longer: update the `icedepot` stack with the latest template and `SignInDays` 90, or set it in the IAM console as `docs/aws-access.md` explains, then run `aws login` again. A short duration SHALL NOT be a health problem and SHALL NOT change the exit code of `icedepot status`.

#### Scenario: Not set
- **WHEN** the user's login profile has no sign-in duration
- **THEN** both say the sign-in lasts 12 hours (AWS's default) and how to make it longer, and `icedepot status` still exits with status 0 when the bucket is healthy

## ADDED Requirements

### Requirement: MFA shown
When the signed-in identity is an IAM user, IceDepot SHALL read whether that user has an MFA device (`iam:ListMFADevices` on itself, with the sign-in session, not the role) and say so on the health page, the setup page and in `icedepot status`. When it cannot be read, nothing is claimed about it. MFA that is not on SHALL NOT be a health problem.

#### Scenario: No device yet
- **WHEN** the IceDepot user has no MFA device
- **THEN** the health page says MFA is not on yet, that deleting needs it, and links to the setup steps, and `icedepot status` still exits with status 0 when the bucket is healthy

#### Scenario: Refused
- **WHEN** `ListMFADevices` is refused
- **THEN** nothing about MFA is shown on the health page, and nothing fails
