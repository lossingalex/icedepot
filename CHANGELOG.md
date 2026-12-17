# Changelog

All notable changes to IceDepot are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Engineering setup: uv project, one command for all checks (`uv run poe check`), test isolation from real AWS accounts, pre-commit hooks with secret scanning, CI on Linux, macOS and Windows, OpenSpec for spec-driven development, and `CLAUDE.md` with the safety rules (S9).
- Open-source files: Apache-2.0 license, NOTICE, README with disclaimer, contributing guide, code of conduct, security policy, issue and pull request templates, Dependabot, and a CI scan of the full history for secrets (S8).
- The `icedepot` command and a first local web page: `uv run icedepot` starts a server on 127.0.0.1 only, protected by a one-time launch token, Host and Origin checks and a strict Content Security Policy, and opens a home page with the version and status. Not published to PyPI; run it from a clone.
- AWS setup and sign-in: a setup template bundled in the package that creates the archive bucket (private, encrypted, versioned, with lifecycle rules), a restore-ready email, a monthly budget alert, the IceDepotUser and IceDepotAdmin roles, and an everyday IAM user for browser sign-in. The setup page and `icedepot setup aws` give the template and the console steps; the app never deploys the stack and never asks for a password. IceDepot signs in through `aws login` and the IceDepotUser role, and the home page and `icedepot status` show who is signed in and a read-only bucket health check.
- `icedepot scan <folder>`: lists the files IceDepot would archive, with ignore rules (`--ignore` adds patterns), cloud-only placeholders flagged with the size to download (the macOS dataless flag used by iCloud Drive and File Provider apps, and the Windows recall and offline attributes used by OneDrive and iCloud for Windows; older `.Name.icloud` stubs are skipped and listed), Google pointer files and photo libraries skipped and listed, and links never followed. `--hash` adds SHA-256 and duplicates inside the folder, after checking there is room for the cloud-only files. Read-only, no AWS call. A new safety test fails if the code ever calls a file delete, move, rename or trash function.
- `icedepot archive <folder> --dry-run`: shows the archive plan for a folder: the files to upload under `data/<collection>/`, the files already archived, copies of archived files and copies inside the folder (recorded as other paths, not uploaded), files renamed with ` (2)` so nothing archived is overwritten, and paths too long for an S3 key. `--collection` names the collection (default: the folder's name). It reads the new local catalog (`catalog.sqlite` in the app data folder) without changing it, and makes no AWS call.
- `icedepot archive <folder>`: archives a folder to Deep Archive after a confirmation (`--yes` skips it). Each file is read once while it is uploaded, with its SHA-256 checked on the way, so a file that changed since hashing is never stored. Every upload carries a full-object CRC64NVME checksum that S3 checks on arrival (files over 64 MiB go up in parts), and every object is then checked against S3's own report (size, checksum, storage class, SHA-256) before the catalog marks it verified. No write can overwrite an object: S3 refuses it (`If-None-Match`), and a name already taken by other content gets ` (2)`. Copies are recorded as other paths, and a manifest of each run is written to `_manifests/`. Sign-in and bucket health are checked before any file is read. A new safety test fails if the code ever writes to S3 without that condition.

### Changed

- The plan now says the app never deletes, moves or trashes local files: it reports which local copies are safe to delete, and the user deletes them. Every delete from the archive asks for confirmation first.
- The `IceDepotAdmin` role (delete and bucket settings) now needs a sign-in with MFA: an IAM user signed in through `aws login` with MFA. Sessions without MFA cannot use it. Everyday work through `IceDepotUser` does not need MFA. To update a stack you already created: in CloudFormation, select the stack, choose Update, "Replace existing template", upload the new template, keep every parameter ("Use existing value" for the password), tick the IAM acknowledgment, and Submit. Only the `IceDepotAdmin` role changes.
- The sign-in plan is now `aws login` only: the in-app sign-in button and the built-in IAM Identity Center sign-in are dropped. Next: `aws login` sessions of up to 90 days, with admin still needing a recent MFA sign-in. An optional access key stays in the backlog. The guide explains which region to give `aws login`.
- Both IceDepot roles can now list the names of the buckets in the account (`s3:ListAllMyBuckets`), so the S3 console's "General purpose buckets" page works after switching role. To update a stack you already created: in CloudFormation, select the stack, choose Update, "Replace existing template", upload the new template, keep every parameter ("Use existing value" for the password), tick the IAM acknowledgment, and Submit. Only the two roles change.

[Unreleased]: https://github.com/lossingalex/icedepot/commits/main
