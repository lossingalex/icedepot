# Proposal

## Why

The maintainer asked for an address that is nicer than `http://127.0.0.1:50496` (2026-12-25). The port also changes at each start today, so the address cannot be remembered.

## What Changes

- The address is `http://icedepot.localhost:4233`. The one with 127.0.0.1 still works.
- The port is 4233 at each start, or a random free one when it is taken. `--port` still picks another.

## Decisions

- **Port 4233**, which spells ICED on a phone keypad (Alex asked for one that is easy to remember and rarely used, 2026-12-25). No common program is known to use it: IANA only has it in a range for VRML servers of the 1990s, and public code on GitHub names `localhost:4233` about 340 times, against 5,800 for 4747 and a million for 4200. Browsers do not block it, and it is below the ports the systems give out by themselves.
- **Separate from the phone's change**, so it can be left out: it is a change and a commit of its own.
- **A `.localhost` name needs no setup.** Chrome, Edge and Firefox send every such name to the computer itself. Safari asks the system, which knows it from macOS 26 on (WebKit bug 160504). So a Mac before that opens 127.0.0.1. The rule looks at the version and asks no name server (safety rule 5).
- **`http://icedepot` without `.localhost`, or without a port, is not done:** both need an administrator's change on the computer.
- **::1 is taken too.** Browsers try the IPv6 loopback address for `localhost` names. If another user's program listened there, it would get the launch token. IceDepot listens there itself, and when it cannot because someone else does, the link uses 127.0.0.1.
- **The token stays new at each start.** So a bookmark works once the link of this run was opened in that browser. Keeping one token for ever would make a bookmark always work, and a stolen token too.

## Impact

- `web/settings.py`, `cli/main.py`, the guide, `docs/SPEC.md` 10.2. No new dependency.
