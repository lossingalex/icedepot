# quality-checks Specification

## Purpose

Defines the checks every IceDepot change must pass, locally and in CI, so that the maintainer and Claude Code work against the same quality and safety bar before anything reaches `main`.

## Requirements

### Requirement: One-command setup
A fresh clone SHALL be set up with one command, `uv sync`, which installs the supported Python version if needed, the package and every development tool from the committed lock file. The project SHALL support Python 3.11.5 and newer: fixed versions of its dependencies need that.

#### Scenario: Fresh clone
- **WHEN** the maintainer runs `uv sync` in a fresh clone on macOS, Windows or Linux with only uv installed
- **THEN** the environment is created from `uv.lock` and `uv run poe check` can run without installing anything else

#### Scenario: Lock file out of date
- **WHEN** `pyproject.toml` changes without `uv.lock` being updated
- **THEN** `uv sync --locked` fails and CI fails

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

### Requirement: OpenSpec validation in CI
CI SHALL run `openspec validate --all --strict` on Linux for every pull request, every push to `main` and every manual run, and fail if any spec or change is invalid.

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
CI SHALL scan the full git history of every pull request, every push to `main` and every manual run for secrets with gitleaks, and SHALL fail when a secret is found in any commit, not only in the latest one.

#### Scenario: Secret in an older commit
- **WHEN** a branch has a commit that added an AWS secret access key, even if a later commit removed it
- **THEN** the secret-scan job fails and names the commit and file

#### Scenario: Clean history
- **WHEN** no commit contains a secret
- **THEN** the secret-scan job passes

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

### Requirement: Manual and push runs do not cancel each other
A manual run and a push run of the same workflow on the same branch SHALL NOT cancel each other. A newer run for the same pull request MAY cancel the older one.

#### Scenario: Manual run during a push run
- **WHEN** the maintainer starts a manual run while a push run on the same branch is queued or running
- **THEN** neither run is cancelled

### Requirement: No code path deletes local files
A test SHALL fail if the source code calls a function that deletes, moves, renames or trashes a file (such as `os.remove`, `os.replace`, `shutil.rmtree`, `shutil.move`, `Path.unlink`, `Path.rename`, or anything from `send2trash`). Each exception SHALL be named in the test.

#### Scenario: A delete call is added
- **WHEN** code under `src/icedepot` calls `os.remove` or `Path.unlink`
- **THEN** the test fails and names the file and line, also when the module is imported under another name (`import shutil as sh`)

#### Scenario: The named exceptions
- **WHEN** the test reads `core/config.py`, `core/service.py`, `core/photos_import.py` and `core/preview_cache.py`
- **THEN** `config.py` holds one call that replaces the settings file, `service.py` one that removes the LaunchAgent file, `photos_import.py` one that removes a staging copy and one that removes an empty staging folder, and `preview_cache.py` one that removes a saved preview and one that removes its empty folder

### Requirement: No code path overwrites archived objects
A test SHALL fail if the source code writes an S3 object (`put_object`, `complete_multipart_upload` or `copy_object`) without the condition `IfNoneMatch="*"`, so S3 refuses to overwrite an existing object. Calls to writes that cannot carry that condition here (`upload_file`, `upload_fileobj`, `copy`, and the resource API's `put`) SHALL also fail the test. Every exception SHALL be named in the test.

#### Scenario: An unconditional write is added
- **WHEN** code under `src/icedepot` calls `put_object` without `IfNoneMatch="*"`
- **THEN** the test fails and names the file and line

### Requirement: Only the bucket root files are replaced
The only exception to the "no overwrites" test SHALL be `core/bucket_files.py`, which may replace `README.txt` and `icedepot.json` with `IfMatch` on the version it read, and SHALL refuse every other key. The test SHALL still fail for a `put_object` with neither `IfNoneMatch="*"` nor `IfMatch` in that file, and for `IfMatch` in any other file.

#### Scenario: Replacing another key
- **WHEN** `core/bucket_files.py` is asked to replace `data/photos/a.jpg`
- **THEN** it refuses and writes nothing

#### Scenario: IfMatch elsewhere
- **WHEN** code outside `core/bucket_files.py` calls `put_object` with `IfMatch` instead of `IfNoneMatch="*"`
- **THEN** the test fails and names the file and line

### Requirement: osxphotos names are checked on macOS
The macOS workflow SHALL install the `apple-photos` extra and run a test that checks, in the installed osxphotos, every module, class, method, option field, parameter and attribute the Photos adapter uses. Elsewhere, and on macOS without the extra, the test SHALL be skipped. The test fakes of osxphotos SHALL offer only names that osxphotos has.

#### Scenario: Method renamed in osxphotos
- **WHEN** the adapter calls a method that the installed osxphotos does not have
- **THEN** the macOS workflow fails and names it

### Requirement: Exceptions of the local delete check
The only calls that check SHALL allow are those on IceDepot's own files: its settings file, replaced in one step when saved; its LaunchAgent file, removed on uninstall; the Photos import's own verified copies in its staging chunk folder; and the copies of previews IceDepot downloaded into its own preview cache, removed to keep its size limit.

#### Scenario: Another delete in the web pages
- **WHEN** a page of the web app calls `Path.unlink`
- **THEN** the test fails, since no file under `web/` is among the exceptions
