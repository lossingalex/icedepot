# Proposal

## Why

Batch 2 of M0 builds the AWS setup, the sign-in and the bucket health check. The plan in `docs/SPEC.md` was written for a technically comfortable user: it assumes the person already has an IAM user or Identity Center and the AWS CLI, and it does not say how the CloudFormation template reaches people while the repository is private. The maintainer wants a person who is not technical to get from a fresh AWS account to a working IceDepot with:

- a sign-in done in a browser page, with no access keys to copy;
- no IAM user created by hand: the one-click setup creates the everyday access too;
- the root login used only once, to approve the setup.

This change updates the plan before batch 2, so batch 2 builds the right thing.

## What Changes

Plan changes in `docs/SPEC.md` only (no code), keeping what already fits:

- **Kept as is:**
  - section 9's stack: one CloudFormation template, with the bucket, lifecycle rules, restore notification, Budget, and the `IceDepotUser` and `IceDepotAdmin` roles;
  - section 10.1's rule: no long-term access keys, short-lived credentials only;
  - section 10.2's server hardening;
  - section 10.1's least-privilege rule: the app works through the `IceDepotUser` role and uses `IceDepotAdmin` only for delete and setup screens.
- **Section 9, AWS setup:**
  - The stack also creates the everyday sign-in identity: one IAM user with a console password. Its name is a setup-form field with the default `icedepot`. The person types a password of their own choosing into the AWS CloudFormation form. AWS asks for a new password at the first sign-in, so the typed one works only once.
  - That user may only sign in, manage its own password and MFA, and switch to the two IceDepot roles. Nobody creates an IAM user by hand.
  - The template moves into the package, at `src/icedepot/aws/icedepot-setup.yaml`, so the installed app can offer it as a download.
  - Approving the stack is the only time the root user is needed. Creating an IAM user means the person ticks AWS's "create IAM resources" box, and the plan says so.
- **New section 9.1, getting the template:**
  - **While the repository is private:** IceDepot's own local page offers the template file as a download, and the person uploads it in the CloudFormation console ("Upload a template file"). The app's `icedepot setup aws` path, which deploys the bundled template, stays as an option.
  - **Once a public copy exists:** a "Launch stack" link opens the CloudFormation console with the template already filled in. That link only works with a template at a public `https://` S3 address, which a private GitHub repository cannot give.
- **Section 10.1, sign-in modes:**
  - "Sign in with your AWS console password in the browser" becomes the main v0.1 mode for non-technical users. It is the same browser flow as `aws login`: AWS's own sign-in page, short-lived credentials, refreshed automatically.
  - IceDepot runs this flow itself if AWS allows it for a third-party app; batch 2 checks this first. If not, the fallback is the AWS CLI's `aws login`, which boto3 already reads.
  - The root banner stays for people who skip the setup user.
- **Section 3, users:**
  - The primary user widens to "has or can create an AWS account; not necessarily technical".
  - The M0 exit criterion becomes: a fresh Mac goes from a fresh AWS account to a healthy bucket, with root used once, and no access key, no IAM user made by hand and no terminal step besides starting IceDepot.
- **Decision log and a new section 23** record these changes. Open question 11 records whether the third-party browser sign-in is allowed, with a build default.
- **`docs/going-public.md`:** a new going-public step hosts a public copy of the template in a small, separate S3 bucket:
  - only that file is public, never the archive bucket;
  - each release gets its own versioned file name;
  - the README gets the "Launch stack" link.

## Capabilities

### New Capabilities
None. The AWS setup and sign-in specs arrive with batch 2, when there is code that does what they say.

### Modified Capabilities
- `open-source-readiness`: a new requirement adds the going-public step "host a public copy of the CloudFormation template". The existing checklist requirement is unchanged.

## Impact

- `docs/SPEC.md`: sections 3, 9 (plus new 9.1), 10.1, 14 (M0 exit criterion), 17, 18, and new section 23.
- `docs/going-public.md`: one new step on the day the repository goes public.
- No code, no dependency, no AWS call. Safety rules unchanged:
  - the `icedepot` IAM user is created by the person's own stack, in their own account;
  - IceDepot never sees the password;
  - IceDepot stores no keys.
