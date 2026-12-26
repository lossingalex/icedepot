## ADDED Requirements

### Requirement: Changing the delete sign-in needs a recent MFA sign-in
The everyday IAM user SHALL be allowed to set, on itself only, the tag `icedepot-delete-sign-in`, with the values `1`, `3`, `7`, `14`, `30` and `session` only and no other tag in the same call, and only in a session signed in with MFA less than 900 seconds (15 minutes) ago.

#### Scenario: Older sign-in
- **WHEN** a sign-in made with MFA more than 15 minutes ago, or without MFA, sets the tag
- **THEN** AWS refuses it, also when another policy of the user would allow it

#### Scenario: Another tag or value
- **WHEN** a recent sign-in with MFA sets another tag, another value, or the tag of another user
- **THEN** AWS refuses it

### Requirement: No other way to change the delete sign-in
The template SHALL deny the everyday IAM user `iam:TagUser` and `iam:UntagUser` explicitly when `aws:MultiFactorAuthPresent` is not `true` or `aws:MultiFactorAuthAge` is 900 or more, also when the key is missing. Reading its own tags (`iam:ListUserTags`) SHALL need no MFA.

#### Scenario: Another policy allows more
- **WHEN** another policy of the user allows `iam:TagUser` on everything, and the MFA sign-in is an hour old
- **THEN** AWS still refuses to change the tag

### Requirement: Longer time for the admin role
For the everyday user only, the tag `icedepot-delete-sign-in` on that user SHALL replace the day of `IceDepotAdmin` by 3, 7, 14 or 30 days (values `3`, `7`, `14`, `30`) or by no limit of age (value `session`). MFA SHALL be needed in every case. No tag, or any other value, SHALL leave 1 day. The trust policy SHALL stay within AWS's 2,048 characters with the longest user name.

#### Scenario: Seven days
- **WHEN** the tag is `7` and the user signed in with MFA 6 days ago
- **THEN** AWS allows the switch to `IceDepotAdmin`, and refuses it after 7 days

#### Scenario: Unknown value
- **WHEN** the tag is `365`, or another user of the account has the tag
- **THEN** the limit is 1 day

## MODIFIED Requirements

### Requirement: Admin role needs MFA
`IceDepotAdmin` SHALL be assumable only by a caller whose session carries `aws:MultiFactorAuthPresent` equal to `true` and an `aws:MultiFactorAuthAge` below 86,400 seconds (1 day): in practice an IAM user of the account signed in with MFA, through `aws login` or the console, in the last day. Sessions without MFA, or whose MFA sign-in is older than that (or than the time the user chose), SHALL NOT reach `IceDepotAdmin`. `IceDepotUser` SHALL stay assumable without MFA.

#### Scenario: Admin role trust policy
- **WHEN** the template's policies are read
- **THEN** the `IceDepotAdmin` trust policy allows `sts:AssumeRole` only with the conditions `aws:MultiFactorAuthPresent` equal to `true` (`Bool`, so a missing key is refused) and `aws:MultiFactorAuthAge` less than `86400` (`NumericLessThan`, so a missing key is refused), or, for the everyday user with a known value of the tag, less than that number of days; the statement for `session` still needs `aws:MultiFactorAuthPresent`

#### Scenario: Session without MFA
- **WHEN** a session without MFA, for example from an access key, tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Identity Center session
- **WHEN** a session from `aws sso login` tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Old MFA sign-in
- **WHEN** an `aws login` session whose MFA sign-in was longer ago than the limit tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, the same session can still assume `IceDepotUser`, and a new `aws login` with MFA reaches `IceDepotAdmin` again

#### Scenario: Everyday role does not need MFA
- **WHEN** the template's policies are read
- **THEN** the statements that allow `sts:AssumeRole` on `IceDepotUser` have no MFA condition

### Requirement: MFA step on the setup page
The setup steps SHALL say that MFA is needed for the admin features (deleting from the archive and changing bucket settings), that the person runs `aws login` again after turning it on, and that the admin features need a sign-in with MFA in the last 24 hours, so the person runs `aws login` again before using them, and that a longer time can be chosen in Settings.

#### Scenario: MFA step
- **WHEN** the person reads the MFA step on the setup page
- **THEN** it says MFA is needed for deleting from the archive and changing bucket settings, to run `aws login` again after turning it on, and that admin needs a sign-in with MFA in the last 24 hours

### Requirement: Everyday IAM user
The template SHALL create one IAM user named by the `UserName` parameter (default `icedepot`), with a console password from the NoEcho `ConsolePassword` parameter (at least 14 characters, no default) and `PasswordResetRequired: true`. The user SHALL have no access keys and SHALL only be allowed to sign in, change its own password, manage its own MFA device, choose how old its MFA sign-in may be for `IceDepotAdmin`, and assume the two IceDepot roles.

#### Scenario: Forced password change
- **WHEN** the person signs in to the AWS console for the first time as that user
- **THEN** AWS asks for a new password

#### Scenario: Nothing else allowed
- **WHEN** the template's policies for the user are read
- **THEN** they allow only sign-in, own password and MFA management, reading its own tags and setting the tag `icedepot-delete-sign-in`, and `sts:AssumeRole` on `IceDepotUser` and `IceDepotAdmin`, and the template creates no access key

#### Scenario: Password never in outputs
- **WHEN** the stack outputs are listed
- **THEN** no output contains the password
