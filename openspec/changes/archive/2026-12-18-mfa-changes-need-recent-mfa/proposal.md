# Proposal

## Why

The everyday IAM user may create, enable, deactivate, resync and delete MFA devices with no MFA condition. Its `aws login` sign-in can last 90 days and is a file on the person's computer. Anyone who copies that file can therefore enrol an MFA device of their own on the IceDepot user, or remove the owner's device. With a device of their own, a later sign-in with MFA reaches `IceDepotAdmin`, which only checks that the session has MFA, and can permanently delete every version under `data/`. The admin MFA rule is only as strong as the rules for changing MFA devices.

## What Changes

- The everyday user's MFA device changes (`iam:CreateVirtualMFADevice`, `iam:EnableMFADevice`, `iam:DeactivateMFADevice`, `iam:ResyncMFADevice`, `iam:DeleteVirtualMFADevice`) are allowed only in a session signed in with MFA in the last 15 minutes (`aws:MultiFactorAuthPresent` is `true` and `aws:MultiFactorAuthAge` below 900). Two explicit Deny statements refuse the same actions when either condition fails or its key is missing, so no other policy can open them again. Listing MFA devices stays allowed, so the console's "Security credentials" page still works.
- A stolen sign-in, without MFA or with an MFA sign-in older than 15 minutes, can no longer add or remove an MFA device. A stolen 90-day sign-in made with MFA is more than 15 minutes old after the first quarter hour.
- **First-time setup:** the IceDepot user has no MFA yet, so it cannot add its first device itself. Root, still signed in from creating the stack, assigns the first device to the IceDepot user in IAM (Users, the IceDepot user, Security credentials, Assign MFA device). The setup steps move the MFA step before "Sign out of root". After that, the person can change their own MFA devices in the console within 15 minutes of signing in with MFA. A lost device is still replaced by root, as the guide already says.
- The `IceDepotAdmin` trust policy does not change: it keeps the 12-hour MFA rule.
- Setup page and `icedepot setup aws` (the MFA step, now done as root), README setup, `docs/aws-access.md`, `docs/SPEC.md` section 9 and the decisions table, CHANGELOG.

### Choice

The audit offered two fixes: MFA changes need a recent MFA sign-in (first device assigned by root), or only root may assume `IceDepotAdmin`. The first keeps admin reachable through `aws login` with MFA, as the plan says, and needs root once, in the same root sign-in that creates the stack. The second would make root the everyday admin sign-in, which the plan avoids. A rule "the first device needs no MFA" is not possible: IAM has no condition key for "this user has no MFA device yet", and a user can hold several devices, so it would leave the hole open.

## Existing stacks

Update the `icedepot` stack in CloudFormation: select it, Update, "Replace existing template", upload the new template, keep every parameter ("Use existing value" for the password), tick the IAM acknowledgment, Submit. Only the IceDepot user's inline policy changes; its password and existing MFA devices are kept. A person who has not turned on MFA yet then asks root to assign the first device.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `aws-setup-stack`: the everyday user's MFA rights need a recent MFA sign-in; the setup page's MFA step is done as root.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml`: the everyday user's inline policy.
- `src/icedepot/setup_guide.py`: the MFA step, done as root, before signing out of root.
- Tests in `tests/unit/setup_stack/test_template.py` and `tests/unit/web/test_setup_page.py`.
- README, `docs/aws-access.md`, `docs/SPEC.md`, CHANGELOG.
- No new dependency. Safety rules unchanged; this strengthens rule 3.
- Not tried on a real AWS account (moto does not evaluate these conditions). Manual check for the maintainer: as the IceDepot user signed in without MFA, "Assign MFA device" is refused; root can assign it; after signing in with MFA, adding or removing a device works within 15 minutes and is refused after.
