# Proposal

## Why

Story S8: the maintainer must be able to switch the repository from private to public on any day without cleanup. Today the repository has no license, notices, README or community files, and nothing checks that the history stays free of secrets. Section 16 of `docs/SPEC.md` wanted these "from the first commit", so this change catches up before more code lands.

## What Changes

- **License:** `LICENSE` (Apache License 2.0, full text) and `NOTICE` (Copyright 2026 Alex Lossing, plus a third-party section that grows as dependencies such as ffmpeg through imageio-ffmpeg and vendored web assets arrive). `pyproject.toml` declares `license = "Apache-2.0"`, the license files and the README.
- **README.md:** what IceDepot is, status (pre-alpha, not released yet), install (`uvx icedepot` once released), that the app never deletes local files (it tells you what is safe to delete), a no-telemetry statement, the AWS non-affiliation notice, and links to the spec and CONTRIBUTING. Screenshots come later.
- **How it is built, and a disclaimer:** a short README section saying that the project is built with AI coding agents and uses OpenSpec for spec-driven development, also mentioned in `CONTRIBUTING.md`. The README also gives a plain disclaimer: the software is provided as is, users are responsible for their own use and their own backups, and the license's no-warranty and no-liability terms (Apache-2.0, sections 7 and 8) apply.
- **Community files:** `CONTRIBUTING.md` (setup in one command, the checks, commit style, the OpenSpec workflow, how to propose a change to the bucket layout spec), `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1), `SECURITY.md` (report through GitHub private vulnerability reporting, never in public issues; supported versions), `CHANGELOG.md` (Keep a Changelog, with an Unreleased section).
- **GitHub files:** issue forms for bug reports (OS, version, steps, logs with paths redacted) and feature requests, `config.yml` that disables blank issues and points security reports to private reporting, `pull_request_template.md` (what changed, tests, spec updated yes/no, safety rules respected), and `dependabot.yml` (weekly updates for Python dependencies and GitHub Actions).
- **New checks:** a test that every Python file starts with the SPDX line, and a CI job that scans the full git history for secrets with gitleaks.
- **GitHub settings** (applied through the API where this session can, otherwise listed for the maintainer): squash merge only, delete branches after merge, issues on, wiki and discussions off, Dependabot alerts and security updates on, labels `platform:mac` and `platform:windows`. Actions settings (read-only default permissions, approval for outside contributors) are set by the maintainer in the GitHub UI.
- **docs/going-public.md:** the GitHub settings to keep, and the going-public checklist from section 16.

Already done in S9 and not repeated here: `.gitignore`, `.pre-commit-config.yaml` (with gitleaks), the dependency license check in CI, SPDX lines on the existing Python files.

**Out of scope:**
- Branch protection, secret scanning with push protection, private vulnerability reporting and topics: section 16 sets these on the day the repository goes public. They are listed in the checklist.
- The PyPI environment `pypi` belongs to S10.
- `docs/spec/bucket-layout.md` and `docs/spec/manifest-format.md` come with M1, where the bucket layout is built.

## Capabilities

### New Capabilities
- `open-source-readiness`: what keeps the repository ready to go public. License and notice files, README content, community and security files, issue and PR templates, dependency updates, repository settings and the going-public checklist.

### Modified Capabilities
- `quality-checks`: adds two checks: every Python file carries the SPDX license line, and CI scans the full git history for secrets.

## Impact

- New files: `LICENSE`, `NOTICE`, `README.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`, `.github/ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml,config.yml}`, `.github/pull_request_template.md`, `.github/dependabot.yml`, `docs/going-public.md`, `tests/unit/test_license_headers.py`.
- Changed files: `pyproject.toml` (license metadata), `.github/workflows/ci.yml` (secret-scan job), `CLAUDE.md` (pointer to `docs/going-public.md`).
- No new Python dependencies. CI downloads a pinned gitleaks release, checked against its published checksum.
- Repository settings on GitHub change: merge commits and rebase merges are turned off, and branches are deleted after merge.
