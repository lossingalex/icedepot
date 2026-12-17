# quality-checks Specification

## Purpose

Defines the checks every IceDepot change must pass, locally and in CI, so that the maintainer and Claude Code work against the same quality and safety bar before anything reaches `main`.

## Requirements

### Requirement: One-command setup
A fresh clone SHALL be set up with one command, `uv sync`, which installs the supported Python version if needed, the package and every development tool from the committed lock file. The project SHALL support Python 3.11 and newer.

#### Scenario: Fresh clone
- **WHEN** the maintainer runs `uv sync` in a fresh clone on macOS, Windows or Linux with only uv installed
- **THEN** the environment is created from `uv.lock` and `uv run poe check` can run without installing anything else

#### Scenario: Lock file out of date
- **WHEN** `pyproject.toml` changes without `uv.lock` being updated
- **THEN** `uv sync --locked` fails and CI fails

### Requirement: One command runs all checks
`uv run poe check` SHALL run, in order, the format check, the lint, the type check and the tests, and SHALL exit non-zero if any of them fails. CI SHALL run this same command, so a change that passes locally passes the same checks in CI.

#### Scenario: All checks pass
- **WHEN** the code is formatted, lint-clean, type-correct and every test passes
- **THEN** `uv run poe check` exits with status 0

#### Scenario: Formatting problem
- **WHEN** a Python file is not formatted as ruff format expects
- **THEN** `uv run poe check` exits non-zero and names the file, without changing it

#### Scenario: Failing test
- **WHEN** any test fails
- **THEN** `uv run poe check` exits non-zero

### Requirement: Lint and format rules
Lint and formatting SHALL be checked by ruff, configured only in `pyproject.toml`.

#### Scenario: Lint error
- **WHEN** a Python file breaks an enabled ruff rule
- **THEN** the lint step fails and reports the file, line and rule

### Requirement: Strict types in core
The type check SHALL be strict for `src/icedepot/core/` and normal for the rest of `src/icedepot/`.

#### Scenario: Untyped function in core
- **WHEN** a function in `src/icedepot/core/` has no type annotations
- **THEN** the type check fails

#### Scenario: Untyped function outside core
- **WHEN** a function in `src/icedepot/web/` has no type annotations
- **THEN** the type check does not fail for that reason alone

### Requirement: Core stays independent of the web layer
The checks SHALL fail when any module under `src/icedepot/core/` imports from `icedepot.web`.

#### Scenario: Web import in core
- **WHEN** a module in `src/icedepot/core/` imports anything from `icedepot.web`
- **THEN** `uv run poe check` fails and names the module

### Requirement: Real AWS tests are opt-in
Tests marked `aws` SHALL run only when the environment variable `ICEDEPOT_TEST_BUCKET` is set, and SHALL be reported as skipped otherwise. Tests marked `slow` SHALL be selectable and deselectable with pytest's `-m` option. Unknown markers SHALL fail the test run.

#### Scenario: No test bucket
- **WHEN** the tests run and `ICEDEPOT_TEST_BUCKET` is not set
- **THEN** every `aws` test is skipped with a reason that names `ICEDEPOT_TEST_BUCKET`, and no request reaches a real AWS account

#### Scenario: Test bucket set
- **WHEN** the maintainer sets `ICEDEPOT_TEST_BUCKET` and runs the tests
- **THEN** the `aws` tests run

#### Scenario: Misspelled marker
- **WHEN** a test uses a marker that is not registered
- **THEN** the test run fails

### Requirement: Tests use temporary folders and moto
The test setup SHALL give tests temporary folders and moto-mocked AWS by default, and SHALL make any test that is not marked `aws` unable to reach real AWS credentials.

#### Scenario: AWS credentials on the developer machine
- **WHEN** the developer has real AWS credentials configured and runs the tests without `ICEDEPOT_TEST_BUCKET`
- **THEN** the tests run with fake credentials and do not read the developer's AWS profile

### Requirement: Coverage of core is reported
Every test run through `uv run poe check` SHALL report line and branch coverage of `src/icedepot/core/`. The target is 85%.

#### Scenario: Coverage report
- **WHEN** `uv run poe check` runs the tests
- **THEN** the output includes a coverage report for `src/icedepot/core/` that lists missing lines

### Requirement: Pre-commit hooks
The repository SHALL provide pre-commit hooks that run ruff, ruff format, end-of-file and large-file checks, and gitleaks secret scanning on every commit, once the developer has installed them.

#### Scenario: Secret in a commit
- **WHEN** a developer with the hooks installed tries to commit a file that contains an AWS secret access key
- **THEN** the commit is blocked and gitleaks names the file

#### Scenario: Large file
- **WHEN** a developer tries to commit a file larger than the configured limit
- **THEN** the commit is blocked

### Requirement: Continuous integration
Every push and pull request SHALL run `uv run poe check` in GitHub Actions on Linux with Python 3.11 and 3.13. Pushes to `main` and manual runs SHALL also run it on macOS (Apple Silicon) and Windows with Python 3.11 to 3.13. Workflows SHALL have read-only repository permissions.

#### Scenario: Pull request
- **WHEN** a pull request is opened or updated
- **THEN** the checks run on Linux with Python 3.11 and 3.13, and macOS and Windows jobs do not run

#### Scenario: Push to main
- **WHEN** a commit is pushed to `main`
- **THEN** the checks run on Linux, macOS and Windows with Python 3.11, 3.12 and 3.13

#### Scenario: Manual run
- **WHEN** the maintainer starts the workflow by hand
- **THEN** the full matrix runs

### Requirement: Dependency audit and license check
CI SHALL fail when a locked dependency has a known vulnerability, or when a runtime dependency has a license that is not compatible with Apache-2.0.

#### Scenario: Vulnerable dependency
- **WHEN** pip-audit reports a known vulnerability in a locked dependency
- **THEN** the CI run fails and names the package and advisory

#### Scenario: Incompatible license
- **WHEN** a runtime dependency is licensed under GPL or AGPL
- **THEN** the CI run fails and names the package and license

### Requirement: OpenSpec validation in CI
CI SHALL run `openspec validate --all --strict` on Linux for every push and pull request, and fail if any spec or change is invalid.

#### Scenario: Invalid change
- **WHEN** a pull request contains a change whose scenario has no THEN step
- **THEN** the OpenSpec validation job fails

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

### Requirement: No code path deletes local files
A test SHALL fail if the source code calls a function that deletes, moves, renames or trashes a file (for example `os.remove`, `os.unlink`, `os.rename`, `os.replace`, `shutil.rmtree`, `shutil.move`, `Path.unlink`, `Path.rename`, `Path.replace`, or anything from `send2trash`). The only exception is IceDepot's own settings file in the app data folder, which is replaced in one step when saved; every exception SHALL be named in the test.

#### Scenario: A delete call is added
- **WHEN** code under `src/icedepot` calls `os.remove` or `Path.unlink`
- **THEN** the test fails and names the file and line, also when the module is imported under another name (`import shutil as sh`)

### Requirement: No code path overwrites archived objects
A test SHALL fail if the source code writes an S3 object (`put_object`, `complete_multipart_upload` or `copy_object`) without the condition `IfNoneMatch="*"`, so S3 refuses to overwrite an existing object. Calls to writes that cannot carry that condition here (`upload_file`, `upload_fileobj`, `copy`, and the resource API's `put`) SHALL also fail the test. Every exception SHALL be named in the test.

#### Scenario: An unconditional write is added
- **WHEN** code under `src/icedepot` calls `put_object` without `IfNoneMatch="*"`
- **THEN** the test fails and names the file and line
