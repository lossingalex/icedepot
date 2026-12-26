# Proposal

## Why

AWS's form for the setup stack has a user name box and a password box, so a browser or a password manager can take it for a sign-in form and fill it in. This happened during a real update of the stack (2026-12-26): the user name changed without being noticed. CloudFormation replaces an IAM user when its name changes. It made a new user, and the old one stayed without its password and its permissions, because AWS cannot delete a user that has an MFA device. AWS then said that the MFA code may be out of sync, and refused the right password. Once the old user had a new password, `aws login` said "Authentication failed: Invalid request". None of this names the cause.

## What Changes

- The steps to update the stack (Settings, `icedepot delete-sign-in`, the guide) get a step before the submit: look at the user name, which must still be the one the person signs in with. The submit step says what AWS's last page must show next to it: nothing can be filled in there.
- The setup page and `icedepot setup aws` say in the form step to look at the user name and the password again. When the stack is there already, the setup page also says to update it and not to create it again, with the same warning. When the stack is not found, it asks whether IceDepot worked in this account before.
- The health page's advice to update the stack names it too.
- The guide has a new part, "If you cannot sign in after the update", with the steps that put the name back. These places lead to it: the update steps in Settings, the sign-in page while it waits and when the sign-in did not work, the message for a user without the setup, the setup page when the stack is not found, `icedepot status`, the questions of the guide, and "Locked out?" in `docs/aws-access.md`.
- When AWS no longer renews the sign-in because the user has lost its rights, IceDepot says so in words, with the same link. It showed `LoginInsufficientPermissions`.

## Decisions

- **Words only, no change to the setup template.** Nobody has to update their stack for this.
- **The old user is deleted first** when the name is put back: AWS makes the user again under that name, and the name must be free.
- **The sign-in page always shows the link while it waits**: AWS says why it refuses on its own page only, so IceDepot cannot know.

## Impact

- `setup_guide.py`, `core/health.py` (one sentence), `core/auth.py` (one message), `cli/main.py`, the web templates of the setup, the sign-in and Settings, the guide, `docs/aws-access.md` and the changelog. No new dependency.
