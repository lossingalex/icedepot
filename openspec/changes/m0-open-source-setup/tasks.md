# Tasks

## 1. License and notices

- [ ] 1.1 Add `LICENSE` with the Apache License 2.0 text from `spdx/license-list-data` (`text/Apache-2.0.txt`), and verify it is byte-identical to that source
- [ ] 1.2 Add `NOTICE` (Copyright 2026 Alex Lossing, Apache-2.0 reference, third-party section saying nothing is bundled yet), and verify it matches the NOTICE requirement
- [ ] 1.3 Add `license = "Apache-2.0"`, `license-files = ["LICENSE", "NOTICE"]` and `readme = "README.md"` to `pyproject.toml` (README written in 2.1). Verify `uv build` puts both files in the wheel and sdist with `License-Expression: Apache-2.0`, and that pip-licenses shows `icedepot  Apache-2.0`

## 2. README and community files

- [ ] 2.1 Write `README.md` (what it is, pre-alpha status, install once released, the app never deletes local files, no-telemetry statement, AWS non-affiliation notice, links to `docs/SPEC.md` and `CONTRIBUTING.md`), and verify each README requirement point is present
- [ ] 2.2 Write `CONTRIBUTING.md` (one-command setup, a note that the project is built with AI coding agents and that every change goes through OpenSpec, `uv run poe check`, pre-commit, Conventional Commits, the OpenSpec workflow, proposing bucket layout spec changes, safety rules pointer), and verify its commands run as written on a fresh clone
- [ ] 2.3 Add `CODE_OF_CONDUCT.md` from the Contributor Covenant 2.1 source with the contact method from design Decision 2, and verify that only the placeholder fields differ from the source
- [ ] 2.4 Write `SECURITY.md` (private vulnerability reporting, never public issues, never AWS secrets in reports, supported versions), and verify it against the security policy requirement
- [ ] 2.5 Write `CHANGELOG.md` in Keep a Changelog format with an `Unreleased` section listing S9 and S8, and verify the format
- [ ] 2.6 Add to `README.md` a short "How IceDepot is built" section (AI coding agents, OpenSpec for spec-driven development, link to `openspec/specs/`) and a "Disclaimer" section (provided as is, users responsible for their own use and backups, Apache-2.0 sections 7 and 8 apply), and verify both against their requirements

## 3. GitHub files

- [ ] 3.1 Add `.github/ISSUE_TEMPLATE/bug_report.yml` and `feature_request.yml` (issue forms; bug form requires OS, version and steps, and warns to redact paths and secrets) and `config.yml` (blank issues off, link to private vulnerability reporting). Verify they parse with `check-yaml` and match GitHub's issue-form schema keys
- [ ] 3.2 Add `.github/pull_request_template.md` (what changed, tests, spec updated yes/no, safety rules respected), and verify it renders on the pull request for this change
- [ ] 3.3 Add `.github/dependabot.yml` (ecosystems `uv` and `github-actions`, weekly, grouped), and verify that GitHub accepts it: no Dependabot configuration error on the repository after push

## 4. New checks

- [ ] 4.1 Add `tests/unit/test_license_headers.py`. Verify it passes on the tree, and fails naming the file when a scratch `.py` file has no SPDX line (remove the scratch file)
- [ ] 4.2 Add the `secrets` job to `ci.yml` (full history, pinned gitleaks release verified against `checksums.txt`, read-only permissions). Verify with actionlint, and locally with the same gitleaks version: a scratch branch with a fake AWS secret added in one commit and removed in the next fails the scan, and the real history passes

## 5. Repository settings and going public

- [ ] 5.1 Apply the repository settings through the GitHub REST API (squash merge only, delete branches after merge, issues on, wiki and discussions off, Dependabot alerts and security updates on, labels `platform:mac` and `platform:windows`), and verify each by reading it back. Record any setting the session cannot change
- [ ] 5.2 Write `docs/going-public.md`: the settings to keep while private, the Actions settings the maintainer sets by hand, any setting from 5.1 that could not be applied, and the going-public checklist from section 16. Verify it against the going-public requirement
- [ ] 5.3 Add a pointer to `docs/going-public.md` in `CLAUDE.md`, and verify `uv run poe check` and `openspec validate --all --strict` pass

## 6. Integration check

- [ ] 6.1 Push the branch, open the pull request, and verify that every CI job that runs on a pull request is green (including `secrets`), that the PR template was used, and that a fresh clone passes `uv sync --locked` and `uv run poe check` with a clean `git status`

## Workflow follow-up

- Maintainer reviews the result; then `/openspec-archive-change m0-open-source-setup` on the same branch before merge, which adds `openspec/specs/open-source-readiness` and two requirements to `openspec/specs/quality-checks`.
- Merge the pull request once CI is green.
