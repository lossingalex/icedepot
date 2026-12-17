# Spec Delta

## MODIFIED Requirements

### Requirement: Continuous integration
Every pull request, every push to `main`, every manual run and every published GitHub release SHALL run `uv run poe check` in GitHub Actions on Linux with Python 3.11 and 3.13. Pushes to other branches and tag pushes SHALL NOT start CI. Only manual runs and published releases SHALL also run it on Linux with Python 3.12 and on Windows with Python 3.11 to 3.13. Workflows SHALL have read-only repository permissions.

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the checks run once, on Linux with Python 3.11 and 3.13, and macOS and Windows jobs do not run

#### Scenario: Push to a branch other than main
- **WHEN** a commit or a tag is pushed, and it is not a push to `main`
- **THEN** no CI run starts for that push

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`
- **THEN** the main CI workflow runs the checks on Linux with Python 3.11 and 3.13 only, and macOS and Windows jobs do not run

#### Scenario: Manual run
- **WHEN** the maintainer starts the main CI workflow by hand
- **THEN** it runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

#### Scenario: Release
- **WHEN** a GitHub release is published
- **THEN** the main CI workflow runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

### Requirement: OpenSpec validation in CI
CI SHALL run `openspec validate --all --strict` on Linux for every pull request, every push to `main`, every manual run and every published release, and fail if any spec or change is invalid.

#### Scenario: Invalid change
- **WHEN** a pull request contains a change whose scenario has no THEN step
- **THEN** the OpenSpec validation job fails

### Requirement: Secret scan of the full history
CI SHALL scan the full git history of every pull request, every push to `main`, every manual run and every published release for secrets with gitleaks, and SHALL fail when a secret is found in any commit, not only in the latest one.

#### Scenario: Secret in an older commit
- **WHEN** a branch has a commit that added an AWS secret access key, even if a later commit removed it
- **THEN** the secret-scan job fails and names the commit and file

#### Scenario: Clean history
- **WHEN** no commit contains a secret
- **THEN** the secret-scan job passes

### Requirement: macOS CI workflow
macOS (Apple Silicon) SHALL run `uv run poe check` with Python 3.11 to 3.13 in a workflow separate from the main CI workflow, only on manual runs and published releases. A macOS job that GitHub never gives a runner SHALL NOT change the result of the main CI workflow, and the macOS workflow SHALL be re-runnable on its own.

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`
- **THEN** the macOS workflow does not run

#### Scenario: Manual run
- **WHEN** the maintainer starts the macOS workflow by hand
- **THEN** it runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: Release
- **WHEN** a GitHub release is published
- **THEN** the macOS workflow runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the macOS workflow does not run

#### Scenario: No macOS runner
- **WHEN** GitHub gives a macOS job no runner and cancels it
- **THEN** the job shows as cancelled with no steps run, the macOS run may show as failed, the main CI workflow keeps its own result, and the maintainer can re-run the macOS workflow alone

### Requirement: Manual and push runs do not cancel each other
A manual run and a push run of the same workflow on the same branch SHALL NOT cancel each other, and manual and release runs SHALL NOT be cancelled by a newer run. A newer push to the same pull request, or a newer push to `main`, SHALL cancel the run still going for the older commit.

#### Scenario: Manual run during a push run
- **WHEN** the maintainer starts a manual run while a push run on the same branch is queued or running
- **THEN** neither run is cancelled

#### Scenario: Newer push to a pull request
- **WHEN** a new commit is pushed to a pull request while the run for its previous commit is queued or running
- **THEN** the older run is cancelled and the new commit is checked

#### Scenario: Newer push to main
- **WHEN** a commit is pushed to `main` while the push run for the previous commit is queued or running
- **THEN** the older run is cancelled and the new commit is checked
