## MODIFIED Requirements

### Requirement: One-command setup
A fresh clone SHALL be set up with one command, `uv sync`, which installs the supported Python version if needed, the package and every development tool from the committed lock file. The project SHALL support Python 3.11.5 and newer: fixed versions of its dependencies need that.

#### Scenario: Fresh clone
- **WHEN** the maintainer runs `uv sync` in a fresh clone on macOS, Windows or Linux with only uv installed
- **THEN** the environment is created from `uv.lock` and `uv run poe check` can run without installing anything else

#### Scenario: Lock file out of date
- **WHEN** `pyproject.toml` changes without `uv.lock` being updated
- **THEN** `uv sync --locked` fails and CI fails

### Requirement: Dependency audit and license check
CI SHALL fail when a locked dependency has a known vulnerability, also one that only an extra or another system uses, or when a runtime dependency has a license that is not compatible with Apache-2.0. The only vulnerabilities let through SHALL be ones the maintainer allowed by name, for a dependency with no fixed version, in code IceDepot does not use; the workflow SHALL say why and when to remove each one.

#### Scenario: Vulnerable dependency
- **WHEN** pip-audit reports a known vulnerability in a locked dependency
- **THEN** the CI run fails and names the package and advisory

#### Scenario: Allowed advisory
- **WHEN** the only advisory found is one the workflow names as allowed
- **THEN** the audit passes, and any other advisory for the same package still fails it

#### Scenario: Incompatible license
- **WHEN** a runtime dependency is licensed under GPL or AGPL
- **THEN** the CI run fails and names the package and license

#### Scenario: Only for a Mac
- **WHEN** a package that only the Apple Photos extra installs, on macOS, has a known vulnerability
- **THEN** the audit, which runs on Linux, fails and names it
