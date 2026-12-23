# Proposal

## Why

A sign-in lasts up to 90 days, and IceDepot has no way to end it. On a shared computer, or before giving one away, the person has to know the terminal command `aws logout`. Alex asked for a button that removes the sign-in.

## What `aws logout` does

Checked in the source of AWS CLI 2.32.0 and 2.44.7 (the command is the same in both) and in [AWS's guide](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html):

- It removes one file, the profile's sign-in under `~/.aws/login/cache/`. That file holds the only thing that can renew the sign-in, so this computer cannot use it any more.
- It does **not** tell AWS. The session at AWS goes on until its end, and a copy of the file made earlier would still work.
- The file is named after the user, not after the profile. Two profiles signed in as the same user share it, and both are signed out.
- Programs that already hold keys keep them until they end: 15 minutes for the sign-in's own, and one hour for those of the IceDepotUser role.

AWS can end a session on its side ([session management](https://docs.aws.amazon.com/signin/latest/userguide/oauth-sign-in-session-management.html)): `aws signin batch-revoke-sessions`. The IceDepot user of the setup stack has no right for it (AWS's managed policy `SignInLocalDevelopmentAccess` allows only signing in), so an administrator does it.

## What Changes

- A page `/sign-out`: who is signed in, what signing out changes, and a **Sign out** button. It runs `aws logout` for the one profile IceDepot uses. Links to it are in the menu, on the health page and on the sign-in page.
- An upload under way is stopped first, as with **Stop**: it ends the current file, writes its records and gives the archive lock back. After one minute it is cut short, so that signing out always ends.
- From then on IceDepot refuses to use any AWS key it still holds in memory, also for work that already runs.
- The page says plainly that AWS itself is not told, and shows how an administrator ends the session there.
- After signing out, the pages say "Your AWS sign-in has ended" instead of the name of an error of the AWS library.

## Not in this change

- Ending the session at AWS from the button. It needs a new right in the setup stack, so every person would have to update the stack first.
- A terminal command: `aws logout` is one already, and the page shows it.
- Other ways to sign in (access keys, Identity Center, roles): IceDepot did not make those, and leaves them alone.

## Impact

- `core/auth.py`, `core/aws_login.py`, `web/runner.py`, `web/sign_in.py`, a new `web/sign_out.py` with its templates, the menu, the guide and `docs/aws-access.md`. No new dependency and no change to the setup stack.
- Safety rules: IceDepot deletes no file itself. The AWS CLI removes its own sign-in file. No key is read, shown or logged: IceDepot only looks whether the file is there.
