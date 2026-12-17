# Proposal

## Why

The plan still promises two sign-in features that will not come:

- **A built-in "Sign in with AWS" button** (open question 11). AWS documents no sign-in client for apps other than its own tools. The IAM data lists `signin:CreateOAuth2PublicClient`, a lead that was never explored. The maintainer dropped the button by decision on 2026-12-17.
- **A built-in IAM Identity Center sign-in and device code** (v0.4, milestone M4). Identity Center is harder to set up than the IAM user the setup stack creates, and since `admin-role-mfa` its sessions cannot reach `IceDepotAdmin`. The maintainer decided on 2026-12-17 to drop it.

Keeping them in the plan sends future work the wrong way. The maintainer also wants fewer sign-ins: `aws login` sessions of up to 90 days are now possible and become the plan, and an optional access key stays in the backlog to decide later.

## What Changes

- **`aws login` is the one supported sign-in.** The person installs the AWS CLI (2.32 or newer) and runs `aws login` as the everyday IAM user. The sign-in renews itself every 15 minutes, for up to 12 hours by default.
- **Planned: 90-day sign-in** (maintainer's decision, 2026-12-17). Since 2026-12-14 AWS lets each IAM user's `aws login` sessions last up to 90 days (the user's **Sign-in duration** setting, `MaxSigninSessionDuration` on its login profile, 1 hour to 90 days; it does not change console sessions). The plan is to set the everyday user to 90 days, so the person signs in about four times a year. A later change builds it: set the duration in the setup stack if CloudFormation supports it, otherwise as a console step done as root during setup; and add `aws:MultiFactorAuthAge` (for example at most 12 hours) to the `IceDepotAdmin` trust policy, so a 90-day session can do everyday work but admin still needs a recent MFA sign-in. Risk to weigh: the `aws login` session is kept in a plain file in the home folder (`~/.aws/login/cache/`). A copy of that file on another machine may give the same access as a leaked access key (see below) for up to 90 days. Both need a real-account test: whether `aws login` sessions carry the MFA age at all, and whether a copied session file works on another machine.
- **Other sessions still work but are not supported:** IceDepot reads any session from the boto3 chain (Identity Center, environment variables, profiles), but the docs and the setup cover only `aws login`. Identity Center sessions never reach admin.
- **Dropped from the plan:** the in-app "Sign in with AWS" button (open question 11 closed: AWS documents no sign-in client for other apps; dropped by decision), the built-in Identity Center sign-in, the device code fallback, and the `keyring` dependency and "remember me" refresh tokens that only those needed (M4, sections 6, 10.1, 10.2, references).
- **Backlog item, to decide later (Could, after 1.0): optional access-key sign-in.** With 90-day sessions planned, it may not be needed; it stays listed so the decision is not lost. The person creates an access key for the everyday IAM user in the AWS console and stores it with the AWS CLI (`aws configure`); IceDepot reads it through the boto3 chain and never asks for, shows or stores it (safety rule 4 holds). Such a session has no MFA, so it reaches `IceDepotUser` only, never `IceDepotAdmin`. What a leaked key still exposes, through `IceDepotUser`: reading every thumbnail and preview, starting paid restores, overwriting archived files (the old version is kept for 180 days), and deleting IceDepot's own records under `_catalog/` and `_restores/`. Trade-off: the key works until it is deleted, so it must be rotated (for example every 90 days) and deleted when no longer used. Never root keys: they cannot be limited and open the whole account. Building it needs a later change (the setup stack would have to let the user manage its own keys; today it creates none).
- **Wording:** the `IceDepotAdmin` rule speaks of "sessions without MFA" first, in the spec, the template comment, `docs/aws-access.md` (the Identity Center section shrinks to one line under "Other sign-ins": works, not supported, no admin) and the CHANGELOG.
- `docs/SPEC.md`: sections 4.6 (backlog row), 6, 9, 10.1, 10.2, 14 (M4), 17 (question 11), 18 (decision log), 19 (references), and a new section 24 listing this change.

No code changes. What the app does today does not change: it reads any session from the boto3 chain, and AWS refuses `IceDepotAdmin` to every session without MFA.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `aws-setup-stack`: the "Admin role needs MFA" requirement states the general rule (sessions without MFA, for example access keys, are refused) and adds a scenario for an access-key session. The Identity Center scenario stays: it is still how AWS behaves, even though IceDepot no longer plans an Identity Center sign-in.

## Impact

- `docs/SPEC.md`, `docs/aws-access.md`, `CHANGELOG.md`.
- `src/icedepot/aws/icedepot-setup.yaml`: one comment line.
- No dependency added; `keyring` leaves the plan (it was never installed).
