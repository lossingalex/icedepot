# Design

## Context

See proposal.md (Why). S9 already added `.gitignore`, pre-commit with gitleaks, the dependency license check and SPDX lines on the existing Python files. The repository is private, all commits use GitHub noreply addresses, and the existing labels already include `good first issue` and `help wanted`. Current settings that differ from section 16: merge commits and rebase merges are allowed, and branches are not deleted after merge. This session can change repository settings through the GitHub REST API, but not the Actions settings.

## Goals / Non-Goals

**Goals:**
- Every file named in section 16 exists, with official texts copied unchanged where they are standard documents.
- What can be checked automatically is checked in CI: SPDX lines and secrets in history.

**Non-Goals:**
- No marketing README: no badges beyond CI, no screenshots yet.
- No settings that section 16 reserves for the day the repository goes public.

## Decisions

**1. Standard texts come from their official sources, unchanged.** The Apache License 2.0 text comes from the SPDX license list (`spdx/license-list-data`, `text/Apache-2.0.txt`). Contributor Covenant 2.1 comes from its own repository (`EthicalSource/contributor_covenant`). Only the placeholder fields are filled in. Alternative: writing them from memory. A license must be the exact text.

**2. Code of conduct contact.** Contributor Covenant needs a contact method. Build default: "contact the maintainer privately through the contact details on the [@lossingalex GitHub profile](https://github.com/lossingalex)", so no email address is put into the repository. The maintainer can replace this with a dedicated address. See Open Questions.

**3. License metadata (PEP 639).** In `pyproject.toml`: `license = "Apache-2.0"`, `license-files = ["LICENSE", "NOTICE"]` and `readme = "README.md"`. uv_build supports these. Classifiers and project URLs belong to the packaging change.

**4. SPDX check as a test.** `tests/unit/test_license_headers.py` reads every `*.py` file under `src/` and `tests/` and checks the first line (or the second, after a shebang). It sits next to the architecture test, so it runs in `poe check`, locally and in CI. Alternative: a pre-commit hook such as `insert-license`. That runs only for people who installed the hooks, and CI would still need a separate job.

**5. Full-history secret scan in CI.** A new job `secrets` checks out with `fetch-depth: 0`, downloads a pinned gitleaks release from GitHub, verifies it against the release's `checksums.txt`, and runs `gitleaks git --redact --verbose .`. Alternative: `gitleaks/gitleaks-action`. That needs a license key for organizations and adds a third-party action with write-ish behaviour (PR comments); the binary is simpler and needs read-only permissions. Pre-commit stays the first line of defence; CI is the one that also covers commits made without the hooks.

**6. Dependabot.** Ecosystem `uv` (reads `uv.lock`) and `github-actions`, both weekly, with small grouped updates: one pull request for dev tools, one for actions. Dependabot keeps SHA pins and their version comments in sync.

**7. Repository settings.** Applied by the apply step through the REST API (`PATCH /repos/{owner}/{repo}` for merge options, wiki, discussions and branch deletion; `PUT .../vulnerability-alerts` and `PUT .../automated-security-fixes` for Dependabot; `POST .../labels` for the two new labels). Each is read back to verify it. Settings the API does not reach from this session, the Actions permissions and the approval rule for outside contributors, are listed in `docs/going-public.md` for the maintainer. If the session's permissions refuse an API change, it is listed there as well, and the maintainer applies it.

**8. Issue forms, not markdown templates.** YAML issue forms can mark fields required and show the redaction warning in the form itself. `config.yml` turns off blank issues and adds a contact link to the repository's security advisories page.

**9. Where the going-public steps live.** `docs/going-public.md` is the single checklist. CLAUDE.md gets one line pointing to it, so an agent asked to "make the repo public" finds the steps.

**10. CHANGELOG starts with Unreleased.** It lists the M0 work merged so far (S9, S8). S10 turns it into `0.1.0a1` at release time.

## Risks / Trade-offs

- [Settings changes are refused by this session's permission checks] → Listed in `docs/going-public.md` for the maintainer, and called out in the apply report. Nothing else depends on them.
- [gitleaks finds a false positive in old history, for example the fake credentials in `tests/conftest.py`] → The values are the plain word `testing`, which gitleaks does not flag. If a false positive appears, add a narrow `.gitleaks.toml` allowlist entry for that path and rule, with the reason in the commit.
- [Dependabot opens many pull requests at once while private, using Actions minutes] → Grouped updates and a weekly schedule keep it to about two pull requests a week, Linux jobs only.
- [The README claims an install command that does not work yet] → The install section says plainly that it works once the first alpha is published.

## Migration Plan

None. Repository settings changes can be reverted in GitHub settings.

## Open Questions

- Code of conduct contact: keep the GitHub-profile default (Decision 2), or use a dedicated email address? This changes one line, not the plan.
