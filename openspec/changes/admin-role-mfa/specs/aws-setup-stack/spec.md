# Spec Delta

## ADDED Requirements

### Requirement: Admin role needs MFA
`IceDepotAdmin` SHALL be assumable only by a caller who signed in with MFA (`aws:MultiFactorAuthPresent` is `true`), whether the caller is the everyday IAM user or another identity in the account. `IceDepotUser` SHALL stay assumable without MFA.

#### Scenario: Admin role trust policy
- **WHEN** the template's policies are read
- **THEN** every statement that allows `sts:AssumeRole` on `IceDepotAdmin`, in its trust policy and in the everyday user's policy, carries the condition `aws:MultiFactorAuthPresent` equal to `true`

#### Scenario: Everyday role does not need MFA
- **WHEN** the template's policies are read
- **THEN** the statements that allow `sts:AssumeRole` on `IceDepotUser` have no MFA condition

### Requirement: MFA step on the setup page
The setup page SHALL say that MFA is needed for the admin features (deleting from the archive and changing bucket settings), and that the person signs in again with `aws login` after turning it on.

#### Scenario: MFA step
- **WHEN** the person reads the MFA step on the setup page
- **THEN** it says MFA is needed for deleting from the archive and changing bucket settings, and to run `aws login` again after turning it on
