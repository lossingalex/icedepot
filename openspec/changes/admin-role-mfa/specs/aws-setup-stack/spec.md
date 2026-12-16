# Spec Delta

## ADDED Requirements

### Requirement: Admin role needs MFA
`IceDepotAdmin` SHALL be assumable only by a caller whose session carries `aws:MultiFactorAuthPresent` equal to `true`: in practice an IAM user of the account signed in with MFA through `aws login`. Identity Center sessions SHALL NOT reach `IceDepotAdmin`. `IceDepotUser` SHALL stay assumable without MFA.

#### Scenario: Admin role trust policy
- **WHEN** the template's policies are read
- **THEN** the `IceDepotAdmin` trust policy allows `sts:AssumeRole` only with the condition `aws:MultiFactorAuthPresent` equal to `true` (`Bool`, so a missing key is refused)

#### Scenario: Identity Center session
- **WHEN** a session from `aws sso login` tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Everyday role does not need MFA
- **WHEN** the template's policies are read
- **THEN** the statements that allow `sts:AssumeRole` on `IceDepotUser` have no MFA condition

### Requirement: MFA step on the setup page
The setup page SHALL say that MFA is needed for the admin features (deleting from the archive and changing bucket settings), and that the person signs in again with `aws login` after turning it on.

#### Scenario: MFA step
- **WHEN** the person reads the MFA step on the setup page
- **THEN** it says MFA is needed for deleting from the archive and changing bucket settings, and to run `aws login` again after turning it on
