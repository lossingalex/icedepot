# Spec Delta

## MODIFIED Requirements

### Requirement: README content
`README.md` SHALL say what IceDepot is, its status (pre-alpha), how to install it, that the app never deletes, moves or trashes local files (it reports which local copies are safe for the user to delete), that it collects no telemetry, and that IceDepot is an independent project not affiliated with or endorsed by Amazon Web Services. It SHALL link to `docs/SPEC.md` and `CONTRIBUTING.md`.

#### Scenario: First visit
- **WHEN** a visitor opens the repository page
- **THEN** the README shows the pre-alpha status, the never-deletes-local-files promise, the no-telemetry statement and the AWS non-affiliation notice

#### Scenario: Not yet released
- **WHEN** no release is on PyPI
- **THEN** the install section says so, shows the command that will work once released (`uvx icedepot`), and shows how to run IceDepot from a clone (`uv run icedepot`) or install it from the repository (`uv tool install <path-or-git-url>`)
