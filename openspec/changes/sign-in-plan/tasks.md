# Tasks

## 1. Plan (`docs/SPEC.md`)

- [ ] 1.1 Section 10.1: `aws login` is the one supported mode; remove the Identity Center and device code rows; the browser-sign-in row no longer depends on open question 11; the access-key row becomes the backlog item with its trade-offs
- [ ] 1.2 Sections 10.1 (Admin needs MFA, Least privilege) and 9 (`IceDepotAdmin` row): "sessions without MFA" instead of Identity Center
- [ ] 1.3 Section 10.2: no refresh tokens in a keychain; section 6: remove Identity Center PKCE and keyring from the architecture and the `keyring` row
- [ ] 1.4 Section 4.6: backlog row "Optional access-key sign-in" (Could)
- [ ] 1.5 Section 14: remove built-in Identity Center sign-in, device code and keyring from M4
- [ ] 1.6 Section 17: close open question 11 (dropped 2026-12-17)
- [ ] 1.7 Section 18: update the "no long-term access keys" and "`aws login` for now" decisions; add the 2026-12-17 decision
- [ ] 1.8 Section 19: remove the Identity Center references
- [ ] 1.9 New section 24, "Sign-in plan simplified (2026-12-17)"

## 2. Docs and template

- [ ] 2.1 `docs/aws-access.md`: remove the Identity Center section
- [ ] 2.2 CHANGELOG: drop "Identity Center sessions cannot use it for now"; add a Changed entry for the plan
- [ ] 2.3 Template comment on the admin trust policy: "for example access keys" instead of Identity Center

## 3. Verify

- [ ] 3.1 `uv run poe check` and `openspec validate --all --strict` pass
- [ ] 3.2 Identity Center is mentioned only as a session that cannot reach admin, in archived changes, and in the history sections (21 to 23)

## Workflow follow-up

- Archive this change on the same branch before merge
