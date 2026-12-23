# open-source-readiness Specification

## Purpose

Keeps the IceDepot repository ready to be made public on any day: license and notices in place, clear README and community files, safe channels for security reports, sensible repository settings and a written going-public checklist.

## Requirements

### Requirement: Apache-2.0 license
The repository SHALL contain the full Apache License 2.0 text in `LICENSE`, and the package metadata SHALL declare the license as `Apache-2.0` and include `LICENSE` and `NOTICE` in every built distribution.

#### Scenario: License in the package
- **WHEN** the package is built with `uv build`
- **THEN** the wheel and the sdist metadata declare `Apache-2.0` and contain `LICENSE` and `NOTICE`

#### Scenario: License check sees the project license
- **WHEN** the CI license check lists the installed packages
- **THEN** `icedepot` shows `Apache-2.0`, not `UNKNOWN`

### Requirement: NOTICE file
`NOTICE` SHALL state "Copyright 2026 Alex Lossing" and SHALL have a third-party section that lists every bundled or vendored third-party component with its license. A change that bundles or vendors a third-party component SHALL update this section.

#### Scenario: No third-party components yet
- **WHEN** nothing third-party is bundled or vendored
- **THEN** the third-party section says so

### Requirement: README content
`README.md` SHALL say what IceDepot is, its status (pre-alpha), how to install it, that the app never deletes, moves or trashes local files (it reports which local copies are safe for the user to delete), that it collects no telemetry, and that IceDepot is an independent project not affiliated with or endorsed by Amazon Web Services. It SHALL link to `docs/SPEC.md` and `CONTRIBUTING.md`.

#### Scenario: First visit
- **WHEN** a visitor opens the repository page
- **THEN** the README shows the pre-alpha status, the never-deletes-local-files promise, the no-telemetry statement and the AWS non-affiliation notice

#### Scenario: Not yet released
- **WHEN** no release is on PyPI
- **THEN** the install section says so, shows the command that will work once released (`uvx icedepot`), and shows how to run IceDepot from a clone (`uv run icedepot`) or install it from the repository (`uv tool install <path-or-git-url>`)

### Requirement: How the project is built
`README.md` SHALL have a short section (one or two plain sentences) saying that IceDepot is built with AI coding agents and uses OpenSpec for spec-driven development, with a link to `openspec/specs/`. `CONTRIBUTING.md` SHALL say the same and explain that changes go through OpenSpec whoever writes them.

#### Scenario: Visitor asks how the code was written
- **WHEN** a visitor reads the README
- **THEN** it says, in one or two sentences, that IceDepot is built with AI coding agents using OpenSpec

### Requirement: Disclaimer
`README.md` SHALL state plainly, in two or three short sentences and without long legal text, that the software is provided "as is" without warranty, that users use it at their own risk and keep their own backups, and that the Apache License 2.0 applies (sections 7 and 8).

#### Scenario: User about to archive their only copies
- **WHEN** a user reads the README before using IceDepot
- **THEN** a short disclaimer tells them it is provided as is, to use it at their own risk and keep their own backups, and points to the license

### Requirement: Contributor guide
`CONTRIBUTING.md` SHALL explain the setup in one command, the checks to run before a pull request, the commit style, the OpenSpec workflow for changes, and how to propose a change to the bucket layout spec.

#### Scenario: New contributor
- **WHEN** a contributor follows `CONTRIBUTING.md` on a fresh clone
- **THEN** `uv sync` and `uv run poe check` run as written

### Requirement: Code of conduct
`CODE_OF_CONDUCT.md` SHALL contain the Contributor Covenant 2.1 with a working way to reach the maintainer.

#### Scenario: Reporting conduct
- **WHEN** someone needs to report unacceptable behaviour
- **THEN** the code of conduct names a contact method that is not a public issue

### Requirement: Security policy
`SECURITY.md` SHALL ask reporters to use GitHub private vulnerability reporting and never public issues, and SHALL state which versions receive security fixes.

#### Scenario: Vulnerability found
- **WHEN** someone finds a vulnerability
- **THEN** `SECURITY.md` tells them how to report it privately and what versions are supported

#### Scenario: Security issue opened by mistake
- **WHEN** someone starts a new issue
- **THEN** the issue chooser shows a link to private vulnerability reporting next to the issue forms

### Requirement: Changelog
`CHANGELOG.md` SHALL follow the Keep a Changelog format, with an `Unreleased` section and one section per release.

#### Scenario: Before the first release
- **WHEN** nothing has been released
- **THEN** the changelog has only an `Unreleased` section that lists the work merged so far

### Requirement: Issue forms
The repository SHALL offer issue forms for bug reports and feature requests, and SHALL disable blank issues. The bug report form SHALL ask for the operating system, IceDepot version, steps to reproduce and logs, and SHALL ask reporters to redact paths and never paste AWS secrets.

#### Scenario: Bug report
- **WHEN** a user opens a bug report
- **THEN** the form requires the operating system, version and steps, and reminds them to redact paths and secrets

### Requirement: Pull request template
The repository SHALL provide a pull request template with sections for what changed, tests, whether the spec was updated (yes or no) and whether the safety rules are respected.

#### Scenario: New pull request
- **WHEN** someone opens a pull request on GitHub
- **THEN** the description starts from the template

### Requirement: Automated dependency updates
Dependabot SHALL propose updates weekly for the Python dependencies in `uv.lock` and for the GitHub Actions used in workflows.

#### Scenario: New action release
- **WHEN** a pinned GitHub Action publishes a new release
- **THEN** within a week Dependabot opens a pull request that updates the pinned commit and its version comment

### Requirement: Repository settings
The GitHub repository SHALL allow squash merges only, delete branches after merge, keep issues on, and keep the wiki and discussions off while private. Dependabot alerts and security updates SHALL be on. The labels `good first issue`, `help wanted`, `platform:mac` and `platform:windows` SHALL exist.

#### Scenario: Merging a pull request
- **WHEN** a maintainer merges a pull request
- **THEN** only "Squash and merge" is offered and the branch is deleted afterwards

### Requirement: Going-public checklist
`docs/going-public.md` SHALL list the settings to keep while private, the GitHub Actions settings the maintainer sets by hand, and the going-public checklist from section 16 of `docs/SPEC.md`: secret scan of the full history, README reviewed, branch protection and security settings on, topics added, first release tagged.

#### Scenario: Going public
- **WHEN** the maintainer decides to make the repository public
- **THEN** `docs/going-public.md` lists every step needed, in order

### Requirement: Public template hosting step
`docs/going-public.md` SHALL list hosting a public copy of the setup template `aws/icedepot-setup.yaml` as an optional backlog step, not needed to make the repository public. The download from the setup page and `icedepot setup aws` SHALL stay the supported ways to get the template. If the step is done, the template SHALL be hosted in an S3 bucket used for templates only, never an archive bucket, with only the template files public, each under a versioned name.

#### Scenario: Going public without the templates bucket
- **WHEN** the maintainer makes the repository public
- **THEN** `docs/going-public.md` marks the template-hosting step as optional, and people still get the template from the setup page or `icedepot setup aws`

#### Scenario: Following the step
- **WHEN** the maintainer decides to host the template and follows the template-hosting step in `docs/going-public.md`
- **THEN** the step says to create a separate bucket for templates only, to make only the template files public, to upload the template under a versioned name, and to add the "Launch stack" link to the README

#### Scenario: Archive bucket stays private
- **WHEN** the maintainer reads the template-hosting step
- **THEN** it says in plain words never to make an archive bucket or any object in it public

### Requirement: Limitations in the README
`README.md` SHALL have a Limitations section saying that on Windows and Linux HEIC photos get no thumbnail and videos get one only with ffmpeg, that IceDepot does not bundle ffmpeg because common ffmpeg builds and the HEIC and H.265 codecs are under the GPL, how to install ffmpeg (system-wide or with `uv sync --extra video`), and that macOS has no such limitation.

#### Scenario: Windows user without video thumbnails
- **WHEN** a Windows user reads why their videos have no preview
- **THEN** the README's Limitations section explains the reason and gives the install steps

### Requirement: User guide
The repository SHALL have a user guide in `docs/guide/`, linked from `README.md`, that covers every feature a user can reach on the pages or in a terminal, from installing and the AWS setup to restoring files and deleting from the archive. It SHALL be written in plain words for people who do not know AWS or a terminal.

#### Scenario: Someone who never used a terminal
- **WHEN** a person opens the guide for the first time
- **THEN** its first page says what to read in order, and the steps to install, set up and sign in need no other document of the project

### Requirement: The guide follows the app
The guide SHALL name buttons and pages as the app does. A change to a feature SHALL update the guide in the same pull request.

#### Scenario: A button gets a new name
- **WHEN** a change renames a button that the guide names
- **THEN** the same pull request changes the guide

### Requirement: Technical parts are marked
In the guide's pages for everyone, details on AWS services, file formats, internal files and terminal options SHALL be in parts marked "For technical users" that are closed at first, unless the task can only be done in a terminal. Pages wholly for technical users SHALL say so at the top.

#### Scenario: Reading without the technical parts
- **WHEN** a person leaves every technical part closed
- **THEN** the pages still say all they need to archive, look through and restore files

### Requirement: Pictures of the guide are made up
Pictures in the guide SHALL show generated or openly licensed files, a made-up user and a fake account number only.

#### Scenario: New picture
- **WHEN** a picture of the app is added to the guide
- **THEN** it shows no real file, name, bucket or account
