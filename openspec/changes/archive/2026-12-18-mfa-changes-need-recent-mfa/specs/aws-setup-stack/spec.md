# Spec Delta

## MODIFIED Requirements

### Requirement: Everyday user sign-in and MFA rights
The everyday IAM user SHALL get its sign-in rights from AWS's managed `SignInLocalDevelopmentAccess` policy, which `aws login` uses. It SHALL be allowed to create a virtual MFA device under any name, delete a virtual MFA device, enable, deactivate and resync MFA devices on its own user only, and list MFA devices. Every change to an MFA device SHALL need a recent MFA sign-in (next requirement); listing SHALL NOT.

#### Scenario: Sign-in and MFA rights
- **WHEN** the template is read
- **THEN** the user has the managed `SignInLocalDevelopmentAccess` policy, `iam:CreateVirtualMFADevice` on `mfa/*`, and `iam:DeactivateMFADevice` on its own user

#### Scenario: Listing still works
- **WHEN** the template's policies for the user are read
- **THEN** `iam:ListMFADevices` on its own user and `iam:ListVirtualMFADevices` are allowed with no MFA condition

### Requirement: MFA step on the setup page
The setup steps SHALL say that MFA is needed for the admin features (deleting from the archive and changing bucket settings), that the person runs `aws login` again after turning it on, and that the admin features need a sign-in with MFA in the last 12 hours, so the person runs `aws login` again before using them.

#### Scenario: MFA step
- **WHEN** the person reads the MFA step on the setup page
- **THEN** it says MFA is needed for deleting from the archive and changing bucket settings, to run `aws login` again after turning it on, and that admin needs a sign-in with MFA in the last 12 hours

## ADDED Requirements

### Requirement: MFA device changes need a recent MFA sign-in
The everyday IAM user SHALL be allowed to create, delete, enable, deactivate and resync MFA devices only in a session whose `aws:MultiFactorAuthPresent` is `true` and whose `aws:MultiFactorAuthAge` is below 900 seconds (15 minutes). The template SHALL also deny these five actions explicitly when either condition fails or its key is missing, so a stolen sign-in cannot add an MFA device of its own and then reach `IceDepotAdmin`.

#### Scenario: Allow statements carry the conditions
- **WHEN** the template's policies for the user are read
- **THEN** every Allow statement with `iam:CreateVirtualMFADevice`, `iam:DeleteVirtualMFADevice`, `iam:EnableMFADevice`, `iam:DeactivateMFADevice` or `iam:ResyncMFADevice` has the conditions `aws:MultiFactorAuthPresent` equal to `true` (`Bool`) and `aws:MultiFactorAuthAge` less than `900` (`NumericLessThan`)

#### Scenario: Explicit deny without a recent MFA sign-in
- **WHEN** the template's policies for the user are read
- **THEN** one Deny statement refuses the five actions with `BoolIfExists` `aws:MultiFactorAuthPresent` `false`, and another with `NumericGreaterThanEqualsIfExists` `aws:MultiFactorAuthAge` `900`

#### Scenario: Stolen sign-in
- **WHEN** an `aws login` sign-in made without MFA, or with MFA more than 15 minutes ago, tries to create, enable, deactivate, resync or delete an MFA device
- **THEN** AWS refuses it

### Requirement: Root assigns the first MFA device
The setup steps, on the setup page and in `icedepot setup aws`, SHALL have the MFA step done as root, after the stack is created and before the step that signs out of root, because the IceDepot user cannot add its first MFA device itself. The step SHALL say that the IceDepot user can change its own MFA devices only within 15 minutes of a sign-in with MFA, and that MFA turned on later is assigned by root the same way.

#### Scenario: MFA step done as root
- **WHEN** the person reads the setup steps
- **THEN** the MFA step comes after the stack is created and before signing out of root, and names IAM, Users, Security credentials and Assign MFA device

#### Scenario: Later changes
- **WHEN** the person reads the MFA step
- **THEN** it says the IceDepot user can change its MFA devices only within 15 minutes of a sign-in with MFA, and that root assigns MFA turned on later
