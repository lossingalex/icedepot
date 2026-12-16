# Spec Delta

## MODIFIED Requirements

### Requirement: Continuous integration
Every pull request, every push to `main` and every manual run SHALL run `uv run poe check` in GitHub Actions on Linux with Python 3.11 and 3.13. Pushes to other branches SHALL NOT start CI. Pushes to `main` SHALL also run it on macOS (Apple Silicon) with Python 3.13 and on Windows with Python 3.11 to 3.13. Manual runs SHALL also run it on macOS and Windows with Python 3.11 to 3.13. Workflows SHALL have read-only repository permissions.

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the checks run once, on Linux with Python 3.11 and 3.13, and macOS and Windows jobs do not run

#### Scenario: Push to a branch other than main
- **WHEN** a commit is pushed to any branch other than `main`
- **THEN** no CI run starts for that push

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`
- **THEN** the checks run on Linux and Windows with Python 3.11, 3.12 and 3.13, and on macOS with Python 3.13

#### Scenario: Manual run
- **WHEN** the maintainer starts the workflow by hand
- **THEN** the full matrix runs: Linux, macOS and Windows with Python 3.11, 3.12 and 3.13

### Requirement: OpenSpec validation in CI
CI SHALL run `openspec validate --all --strict` on Linux for every pull request, every push to `main` and every manual run, and fail if any spec or change is invalid.

#### Scenario: Invalid change
- **WHEN** a pull request contains a change whose scenario has no THEN step
- **THEN** the OpenSpec validation job fails

### Requirement: Secret scan of the full history
CI SHALL scan the full git history of every pull request, every push to `main` and every manual run for secrets with gitleaks, and SHALL fail when a secret is found in any commit, not only in the latest one.

#### Scenario: Secret in an older commit
- **WHEN** a branch has a commit that added an AWS secret access key, even if a later commit removed it
- **THEN** the secret-scan job fails and names the commit and file

#### Scenario: Clean history
- **WHEN** no commit contains a secret
- **THEN** the secret-scan job passes
