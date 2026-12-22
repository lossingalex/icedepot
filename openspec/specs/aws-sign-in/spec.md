# aws-sign-in Specification

## Purpose

Defines how IceDepot finds the person's AWS sign-in, shows who is signed in, and limits its own work to the least-privilege IceDepot roles, without ever handling long-term keys.

## Requirements

### Requirement: Session from the boto3 chain
IceDepot SHALL get AWS credentials only from the boto3 default credential chain, including `aws login` sessions, and SHALL never ask for, show, log or store an access key, secret key or session token.

#### Scenario: aws login session
- **WHEN** the person has signed in with `aws login`
- **THEN** IceDepot uses that session without asking for anything

#### Scenario: Secrets never shown
- **WHEN** any page, command output or log is produced
- **THEN** it contains no access key, secret key or session token

#### Scenario: Unreadable settings
- **WHEN** IceDepot's `config.toml` is not valid, or `AWS_PROFILE` names a profile that does not exist
- **THEN** IceDepot reports "not signed in" with one plain sentence on the cause, on the home page and in `icedepot status`, and shows no stack trace

### Requirement: Who is signed in
IceDepot SHALL call `sts:GetCallerIdentity` and show the account ID and the signed-in identity's name on the health page and in `icedepot status`.

#### Scenario: Signed in
- **WHEN** a session is found
- **THEN** the health page shows the account ID and the identity name

#### Scenario: Not signed in
- **WHEN** no session is found
- **THEN** the home page says so and shows the `aws login` command and a link to the setup page, and no AWS call fails with a stack trace

### Requirement: Work through the IceDepot roles
After sign-in, IceDepot SHALL assume `IceDepotUser` for every bucket operation, and SHALL assume `IceDepotAdmin` only for setup and delete features. Role credentials SHALL live only in the server process memory. Every S3 call SHALL name the signed-in account as the expected bucket owner (`ExpectedBucketOwner`), so a bucket with IceDepot's name in another account is refused by S3.

#### Scenario: Bucket in another account
- **WHEN** IceDepot makes any S3 call through `IceDepotUser`
- **THEN** the request carries the signed-in account ID as the expected bucket owner

#### Scenario: Everyday work
- **WHEN** IceDepot checks the bucket
- **THEN** the calls are made with `IceDepotUser` credentials, not the sign-in session's own

#### Scenario: Role missing
- **WHEN** the role cannot be assumed because the setup stack is not deployed
- **THEN** the home page says the setup is not done yet and links to the setup page

### Requirement: Root banner
When the signed-in identity is the account root user, IceDepot SHALL show a banner that recommends signing in as the everyday IAM user from the setup stack, and SHALL do no bucket work with the root session.

#### Scenario: Root session
- **WHEN** the person is signed in as root
- **THEN** the banner is shown and the bucket health check is not run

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

### Requirement: MFA shown
When the signed-in identity is an IAM user, IceDepot SHALL read whether that user has an MFA device (`iam:ListMFADevices` on itself, with the sign-in session, not the role) and say so on the health page, the setup page and in `icedepot status`. When it cannot be read, nothing is claimed about it. MFA that is not on SHALL NOT be a health problem.

#### Scenario: No device yet
- **WHEN** the IceDepot user has no MFA device
- **THEN** the health page says MFA is not on yet, that deleting needs it, and links to the setup steps, and `icedepot status` still exits with status 0 when the bucket is healthy

#### Scenario: Refused
- **WHEN** `ListMFADevices` is refused
- **THEN** nothing about MFA is shown on the health page, and nothing fails
