## MODIFIED Requirements

### Requirement: One command runs all checks
`uv run poe check` SHALL run, in order, the format check, the lint, the type check and the tests, and SHALL exit non-zero if any of them fails. CI SHALL run this same command, so a change that passes locally passes the same checks in CI. The tests SHALL run side by side, one process per processor core, with the same result as one at a time.

#### Scenario: All checks pass
- **WHEN** the code is formatted, lint-clean, type-correct and every test passes
- **THEN** `uv run poe check` exits with status 0

#### Scenario: Formatting problem
- **WHEN** a Python file is not formatted as ruff format expects
- **THEN** `uv run poe check` exits non-zero and names the file, without changing it

#### Scenario: Failing test
- **WHEN** any test fails
- **THEN** `uv run poe check` exits non-zero

#### Scenario: Side by side
- **WHEN** `uv run poe check` runs on a computer with four processor cores
- **THEN** the tests run in four processes, and the coverage report counts all of them

### Requirement: Continuous integration
Every pull request, every push to `main` and every manual run SHALL run `uv run poe check` in GitHub Actions on Linux and Windows with Python 3.11, 3.12 and 3.13. A push to `main` SHALL skip those checks only when the merged pull request had the very same files and passed them. Pushes to other branches and tag pushes SHALL NOT start CI. Workflows SHALL have read-only repository permissions.

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the main CI workflow runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

#### Scenario: Push to a branch other than main
- **WHEN** a commit or a tag is pushed, and it is not a push to `main`
- **THEN** no CI run starts for that push

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`, and its files did not already pass in a merged pull request
- **THEN** the main CI workflow runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

#### Scenario: Manual run
- **WHEN** the maintainer starts the main CI workflow by hand
- **THEN** it runs the checks on Linux and Windows with Python 3.11, 3.12 and 3.13

#### Scenario: Files already checked
- **WHEN** a pull request whose run passed is merged and `main` then has the very same files
- **THEN** the checks are not run again on `main`, and the dependency audit, license check, OpenSpec validation and secret scan still run

#### Scenario: GitHub does not answer
- **WHEN** the workflow cannot find out whether the files were already checked
- **THEN** the checks run

### Requirement: macOS CI workflow
macOS (Apple Silicon) SHALL run `uv run poe check` with Python 3.11, 3.12 and 3.13 in a workflow separate from the main CI workflow, on every pull request, every manual run, and every push to `main` whose files did not already pass there in the merged pull request. A macOS job that GitHub never gives a runner SHALL NOT change the result of the main CI workflow, and the macOS workflow SHALL be re-runnable on its own.

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the macOS workflow runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`, and its files did not already pass on macOS in a merged pull request
- **THEN** the macOS workflow runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: Manual run
- **WHEN** the maintainer starts the macOS workflow by hand
- **THEN** it runs the checks on macOS with Python 3.11, 3.12 and 3.13

#### Scenario: No macOS runner
- **WHEN** GitHub gives a macOS job no runner and cancels it
- **THEN** the job shows as cancelled with no steps run, the macOS run may show as failed, the main CI workflow keeps its own result, and the maintainer can re-run the macOS workflow alone

#### Scenario: Merged while macOS waits
- **WHEN** a pull request is merged while its macOS jobs wait for a runner
- **THEN** the macOS checks run on `main`
