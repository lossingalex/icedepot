# Proposal

## Why

A browser or a password manager can put another name in the user name box of AWS's form, and in an update that makes a new user (see the change `warn-auto-filled-user-name`). The steps of IceDepot and the guide warn about it, but somebody who fills in the form without reading them sees nothing. The maintainer agreed to a note on the form itself (2026-12-26).

## What Changes

- The `UserName` parameter of the setup template gets a description. AWS shows it on the form, under the box.

## Decisions

- **No resource changes**, so nobody has to update their stack for this. The note shows from the next time somebody uses a new copy of the template.

## Impact

- `aws/icedepot-setup.yaml` (the text of one parameter), one test, the changelog. No new dependency.
