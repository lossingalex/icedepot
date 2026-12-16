# Spec Delta

## ADDED Requirements

### Requirement: SPDX license line in every Python file
The checks SHALL fail when a Python file under `src/` or `tests/` does not start with `# SPDX-License-Identifier: Apache-2.0` (after an optional shebang line).

#### Scenario: Missing license line
- **WHEN** a Python file under `src/` has no SPDX line at the top
- **THEN** `uv run poe check` fails and names the file

#### Scenario: Empty package marker
- **WHEN** an `__init__.py` contains only the SPDX line
- **THEN** the check passes

### Requirement: Secret scan of the full history
CI SHALL scan the full git history of every push and pull request for secrets with gitleaks, and SHALL fail when a secret is found in any commit, not only in the latest one.

#### Scenario: Secret in an older commit
- **WHEN** a branch has a commit that added an AWS secret access key, even if a later commit removed it
- **THEN** the secret-scan job fails and names the commit and file

#### Scenario: Clean history
- **WHEN** no commit contains a secret
- **THEN** the secret-scan job passes
