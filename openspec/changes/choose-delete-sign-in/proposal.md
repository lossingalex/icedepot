# Proposal

## Why

Deleting from the archive needs a sign-in with MFA from the last 12 hours, a fixed number in the setup stack. Alex found it in the way and asked for a setting: 24 hours by default, a number of days, or as long as the local sign-in is valid, and a new MFA sign-in to change it (2026-12-26).

## What Changes

- **The default is 1 day** instead of 12 hours.
- **Settings has a new part, "Signing in to delete"**: 1, 3, 7, 14 or 30 days, or as long as you are signed in. `icedepot delete-sign-in` does the same in a terminal.
- **AWS keeps the choice and enforces it**, and lets it be changed only in a sign-in with MFA from the last 15 minutes.
- A refused delete names the limit that applies. With a stack made before this change it says 12 hours, and Settings gives the steps to update the stack.

## Decisions

- **The limit stays in AWS.** Three ways were compared:
  - *A field of the stack form.* AWS enforces it, but each change is an update of the stack as root.
  - *A wide rule in AWS and the limit in the app.* Simple, but a copied sign-in used outside IceDepot could delete for up to 90 days whatever the setting says.
  - *A tag on the IAM user that the trust policy reads (chosen).* One update of the stack, then the app changes it, and AWS enforces every value.
- **A list of times, not any number of days.** IAM compares the MFA age with fixed numbers only, so each value is one statement, and a trust policy holds 2,048 characters.
- **No tag, or an unknown value, is 1 day**, so nothing that goes wrong with the tag makes the time longer.
- **A change needs MFA from the last 15 minutes**, as MFA devices do (full audit, H1): two Allow conditions and two explicit Deny statements. MFA devices keep their own 15 minutes, whatever is chosen here, so H1 stays closed.
- **What it costs is said on the page.** With a longer time, somebody with a copy of the sign-in can delete the archive for good, all versions, until that time is over. The typed word `delete` does not stop them.

## Impact

- The setup stack (one update for existing users), `core/delete_limit.py`, `core/auth.py`, the Settings page, the delete pages, one new command, the guide, `docs/aws-access.md`, `docs/SPEC.md` 9, 10.1 and 27. No new dependency.
- Safety rules: none is broken. Only AWS is called, no secret is read, and the confirmation before each delete stays.
- **Not tested on a real account:** AWS's documents do not say from when `aws:MultiFactorAuthAge` counts in an `aws login` session, whose keys are renewed every 15 minutes, nor that `aws:PrincipalTag` is in it.
  - Without the tag the limit stays 1 day, which is harmless.
  - If the age counted from each renewal, it would never pass 15 minutes: no limit of days would hold, and a copied sign-in could change the choice and add its own MFA device at any time (H1). This was so before the change too.
  - **The check, which deletes nothing:** sign in with the MFA code, wait 20 minutes, save another choice. AWS must refuse.
