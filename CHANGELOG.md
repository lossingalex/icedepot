# Changelog

All notable changes to IceDepot are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Engineering setup: uv project, one command for all checks (`uv run poe check`), test isolation from real AWS accounts, pre-commit hooks with secret scanning, CI on Linux, macOS and Windows, OpenSpec for spec-driven development, and `CLAUDE.md` with the safety rules (S9).
- Open-source files: Apache-2.0 license, NOTICE, README with disclaimer, contributing guide, code of conduct, security policy, issue and pull request templates, Dependabot, and a CI scan of the full history for secrets (S8).
- The `icedepot` command and a first local web page: `uv run icedepot` starts a server on 127.0.0.1 only, protected by a one-time launch token, Host and Origin checks and a strict Content Security Policy, and opens a home page with the version and status. Not published to PyPI; run it from a clone.

### Changed

- The plan now says the app never deletes, moves or trashes local files: it reports which local copies are safe to delete, and the user deletes them. Every delete from the archive asks for confirmation first.

[Unreleased]: https://github.com/lossingalex/icedepot/commits/main
