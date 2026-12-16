# Tasks

## 1. Plan updates in docs/SPEC.md

- [ ] 1.1 Section 3: widen the primary user to "has or can create an AWS account; not necessarily technical", and verify the stories table is unchanged
- [ ] 1.2 Section 9: add the everyday IAM user (name from a `UserName` parameter, default `icedepot`; console password typed by the person into a NoEcho `ConsolePassword` parameter; `PasswordResetRequired` as Alex decides in the design's open question; rights limited to signing in, its own password and MFA, and assuming the two roles), narrow role trust to that user plus the account, note `CAPABILITY_NAMED_IAM`, say root is needed only to approve the stack, and move the template path to `src/icedepot/aws/icedepot-setup.yaml`; verify every other row of the section 9 table is unchanged
- [ ] 1.3 New section 9.1 "Getting the template": the local "Download the setup template" button plus "Upload a template file" in the console while private; the "Launch stack" link from a public S3 copy after going public; `icedepot setup aws` kept as an option for people with an admin session
- [ ] 1.4 Section 10.1: make browser sign-in as the `icedepot` user (the `aws login` flow) the main v0.1 mode, run by IceDepot itself if AWS allows it, otherwise `aws login` from the AWS CLI; keep the Identity Center, device code and "never access keys" rows and the root banner; update the least-privilege paragraph
- [ ] 1.5 Section 14: change the M0 exit criterion to "a fresh Mac goes from a fresh AWS account to a healthy bucket in under 15 minutes: root used once, no access key, no IAM user made by hand, no terminal step besides starting IceDepot"
- [ ] 1.6 Section 17: add open question 11 (whether a third-party app may run the browser sign-in flow), with the build default "try it in batch 2; fall back to `aws login` from the AWS CLI"
- [ ] 1.7 Section 18 and new section 23 "Sign-in without keys (2026-12-16)": a decision-log row, plus a table of the areas changed, in the style of section 22

## 2. Going-public step

- [ ] 2.1 Add the template-hosting step to section 2 of `docs/going-public.md`, before "First release tagged": a separate templates bucket, `s3:GetObject` on the template prefix only, no listing, versioned file names never overwritten, never an archive bucket, then the "Launch stack" link in the README; verify it meets every scenario in `specs/open-source-readiness/spec.md`

## 3. Checks

- [ ] 3.1 Verify `openspec validate --all --strict` and `uv run poe check` pass, that no section of `docs/SPEC.md` contradicts the new plan (search for "IAM user", "aws login", "root", "aws/icedepot-setup.yaml"), and that no code changed
