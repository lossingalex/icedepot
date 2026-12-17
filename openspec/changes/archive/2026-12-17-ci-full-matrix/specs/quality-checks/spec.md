## MODIFIED Requirements

### Requirement: Continuous integration
Every pull request, every push to `main` and every manual run SHALL run `uv run poe check` in GitHub Actions on Linux and Windows with Python 3.11, 3.12 and 3.13. Pushes to other branches and tag pushes SHALL NOT start CI. Workflows SHALL have read-only repository permissions.

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the main CI workflow runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

#### Scenario: Push to a branch other than main
- **WHEN** a commit or a tag is pushed, and it is not a push to `main`
- **THEN** no CI run starts for that push

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`
- **THEN** the main CI workflow runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

#### Scenario: Manual run
- **WHEN** the maintainer starts the main CI workflow by hand
- **THEN** it runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

### Requirement: macOS CI workflow
macOS (Apple Silicon) SHALL run `uv run poe check` with Python 3.11, 3.12 and 3.13 in a workflow separate from the main CI workflow, on every pull request, every push to `main` and every manual run. A macOS job that GitHub never gives a runner SHALL NOT change the result of the main CI workflow, and the macOS workflow SHALL be re-runnable on its own.

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the macOS workflow runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`
- **THEN** the macOS workflow runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: Manual run
- **WHEN** the maintainer starts the macOS workflow by hand
- **THEN** it runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: No macOS runner
- **WHEN** GitHub gives a macOS job no runner and cancels it
- **THEN** the job shows as cancelled with no steps run, the macOS run may show as failed, the main CI workflow keeps its own result, and the maintainer can re-run the macOS workflow alone
