# Spec Delta

## MODIFIED Requirements

### Requirement: Admin role needs MFA
`IceDepotAdmin` SHALL be assumable only by a caller whose session carries `aws:MultiFactorAuthPresent` equal to `true`: in practice an IAM user of the account signed in with MFA through `aws login`. Sessions without MFA, for example from an access key or from IAM Identity Center (`aws sso login`), SHALL NOT reach `IceDepotAdmin`. `IceDepotUser` SHALL stay assumable without MFA.

#### Scenario: Admin role trust policy
- **WHEN** the template's policies are read
- **THEN** the `IceDepotAdmin` trust policy allows `sts:AssumeRole` only with the condition `aws:MultiFactorAuthPresent` equal to `true` (`Bool`, so a missing key is refused)

#### Scenario: Session without MFA
- **WHEN** a session without MFA, for example from an access key, tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Identity Center session
- **WHEN** a session from `aws sso login` tries to assume `IceDepotAdmin`
- **THEN** AWS refuses it, and the same session can still assume `IceDepotUser`

#### Scenario: Everyday role does not need MFA
- **WHEN** the template's policies are read
- **THEN** the statements that allow `sts:AssumeRole` on `IceDepotUser` have no MFA condition
