# Proposal

## Why

AWS's form for the setup stack has a user name box and a password box, so a browser or a password manager can take it for a sign-in form and fill it in. This happened during a real update of the stack (2026-12-26): the user name changed without being noticed. CloudFormation replaces an IAM user when its name changes. It made a new user, and the old one stayed without its password and its permissions, because AWS cannot delete a user that has an MFA device. The old user then got "Authentication failed: Invalid request" from `aws login`, which says nothing about the cause.

## What Changes

- The steps to update the stack (Settings, `icedepot delete-sign-in`, the guide) get a step before the submit: look at the user name, which must still be the one the person signs in with.
- The setup page and `icedepot setup aws` say in the form step to look at the user name and the password again. When the stack is there already, the setup page also says to update it and not to create it again, with the same warning.
- The health page's advice to update the stack names it too.
- The guide has a new part, "If you cannot sign in after the update", with the steps that put the name back. Settings links to it.

## Decisions

- **Words only, no change to the setup template.** Nobody has to update their stack for this.
- **The old user is deleted first** when the name is put back: AWS makes the user again under that name, and the name must be free.

## Impact

- `setup_guide.py`, `core/health.py` (one sentence), `web/setup.py`, `web/delete_limit.py`, `web/guide.py`, two templates, the guide and the changelog. No new dependency.
