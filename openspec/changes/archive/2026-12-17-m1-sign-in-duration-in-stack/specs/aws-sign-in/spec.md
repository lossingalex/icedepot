## ADDED Requirements

### Requirement: Sign-in duration shown
When the signed-in identity is an IAM user, IceDepot SHALL read that user's sign-in duration (`iam:GetLoginProfile` on itself, with the sign-in session, not the role) and show it on the home page and in `icedepot status`: the set duration in days or hours, or "12 hours (AWS's default)" when none is set. When it cannot be read (not an IAM user, no right, an error), nothing about it is shown and nothing fails.

#### Scenario: 90 days
- **WHEN** the IceDepot user's sign-in duration is 7776000 seconds
- **THEN** `icedepot status` and the home page say the sign-in lasts up to 90 days, with no advice

#### Scenario: Cannot be read
- **WHEN** `GetLoginProfile` is refused, or the identity is not an IAM user
- **THEN** nothing about the sign-in duration is shown and the rest of the page and of `icedepot status` is unchanged

#### Scenario: Read with the sign-in session
- **WHEN** IceDepot reads the sign-in duration
- **THEN** it calls `iam:GetLoginProfile` with the sign-in session for the user name in the caller ARN, and never shows a secret

### Requirement: Advice for a short sign-in
When the sign-in duration is shorter than 7 days, the home page and `icedepot status` SHALL say how to make it longer: update the `icedepot` stack with the latest template and `SignInDays` 90, or set it in the IAM console as `docs/aws-access.md` explains, then run `aws login` again. A short duration SHALL NOT be a health problem and SHALL NOT change the exit code of `icedepot status`.

#### Scenario: Not set
- **WHEN** the user's login profile has no sign-in duration
- **THEN** both say the sign-in lasts 12 hours (AWS's default) and how to make it longer, and `icedepot status` still exits with status 0 when the bucket is healthy
