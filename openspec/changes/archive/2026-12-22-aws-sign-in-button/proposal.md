# Proposal

## Why

Signing in meant opening a terminal, typing `aws login`, choosing a region and answering no to an offer about AI tools. For a person who does everything else in the browser, that is the hardest step, and it comes back each time the sign-in ends.

An in-app button was dropped on 2026-12-17, because AWS documents no sign-in client for other apps. This one needs none: IceDepot starts AWS's own `aws login` and never takes part in the sign-in itself.

## What Changes

- A page `/sign-in` with a list of AWS regions, the known one chosen, and a button **Sign in to AWS**. It runs `aws login` in the background, so only AWS's page opens in the browser.
- The page shows how far the sign-in is, offers a link when no browser opened, can be cancelled, and says who is signed in at the end.
- When the AWS CLI is missing, or older than 2.32, the page says how to install or update it on this system.
- When the AWS profile already belongs to another sign-in, IceDepot asks before it replaces it. A profile set up another way (access keys, Identity Center, a role) is left alone.
- Any other question of the AWS CLI gets no answer, so nothing ever waits for one.
- The overview, the health page, the setup page and the messages about a missing sign-in lead to this page. The `aws login` command stays there as the other way.

## Not in this change

- No command: in a terminal, `aws login` is the command.
- IceDepot does not install the AWS CLI.
- No sign-in client of IceDepot's own, and no new kind of sign-in.

## Capabilities

### Modified Capabilities

- `aws-sign-in`: the sign-in page and the rules for running `aws login`.
- `bucket-health`, `aws-setup-stack`: the health page and the setup page lead to the sign-in page instead of showing the command.

## Impact

- New `core/aws_login.py` and `web/sign_in.py`; small changes in `core/auth.py` (a sign-in renews itself in the archive's region when the profile has none), `web/look.py`, `web/app.py`, `setup_guide.py`. No new dependency. IceDepot itself makes no new network call: the AWS CLI speaks to AWS.
