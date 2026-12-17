# Tasks

## 1. Plan (`docs/SPEC.md`)

- [ ] 1.1 Section 10.1: `aws login` is the one supported mode; remove the Identity Center and device code rows; the browser-sign-in row no longer depends on open question 11; add the planned 90-day sign-in (per-user Sign-in duration) with the `aws:MultiFactorAuthAge` follow-up for `IceDepotAdmin`; the access-key row becomes the backlog item, to decide later, with its trade-offs and what a leaked key exposes
- [ ] 1.2 Section 9 (`IceDepotUser` and `IceDepotAdmin` rows) and section 10.1 (Admin needs MFA, Least privilege): "sessions without MFA" first; other sessions (Identity Center, environment variables) still work but are not supported or documented
- [ ] 1.3 Section 10.2: no refresh tokens in a keychain; section 6: remove Identity Center PKCE and keyring from the architecture and the `keyring` row
- [ ] 1.4 Section 4.6: rows "90-day sign-in" (Should, later change) and "Optional access-key sign-in" (Could, decide later)
- [ ] 1.5a Section 14: put the 90-day sign-in and the admin MFA-age rule in the next milestone that touches sign-in (M1)
- [ ] 1.5 Section 14: remove built-in Identity Center sign-in, device code and keyring from M4
- [ ] 1.6 Section 17: close open question 11: AWS documents no sign-in client for other apps; dropped by decision 2026-12-17
- [ ] 1.7 Section 18: update the "no long-term access keys" and "`aws login` for now" decisions; add the 2026-12-17 decision
- [ ] 1.8 Section 19: remove the Identity Center references
- [ ] 1.9 New section 24, "Sign-in plan simplified (2026-12-17)"

## 2. Docs and template

- [ ] 2.1 `docs/aws-access.md`: shrink the Identity Center section to one line under "Other sign-ins" (works, not supported, no admin); say the sign-in lasts up to 12 hours by default, and that longer sign-ins (up to 90 days) are planned
- [ ] 2.1b `docs/aws-access.md`, "How IceDepot connects": when `aws login` asks for a region, give the region where the setup stack was created (where the bucket lives). Find it in the console at the top right, next to the account name, or at the end of the bucket name; give its code, for example Sydney is `ap-southeast-2` and N. Virginia is `us-east-1`
- [ ] 2.2 CHANGELOG: drop "Identity Center sessions cannot use it for now"; add a Changed entry for the plan
- [ ] 2.3 Template comment on the admin trust policy: "for example access keys" instead of Identity Center

## 3. Verify

- [ ] 3.1 `uv run poe check` and `openspec validate --all --strict` pass
- [ ] 3.2 No plan for an Identity Center sign-in remains; Identity Center is mentioned only as an unsupported session that cannot reach admin, in archived changes, and in the history sections (21 to 23)

## Workflow follow-up

- Archive this change on the same branch before merge
