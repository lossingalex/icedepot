# Tasks

## 1. Python project

- [x] 1.1 Run `uv init --package --name icedepot` with Python 3.11, remove the generated `main()` and `[project.scripts]` entry, set version `0.1.0a1`, `requires-python = ">=3.11"` and a description, and verify `uv sync` succeeds
- [x] 1.2 Create the empty packages `src/icedepot/{cli,web,core,integrations}/__init__.py`, each starting with the SPDX line, and verify `uv run python -c "import icedepot.core, icedepot.web, icedepot.cli, icedepot.integrations"` succeeds
- [x] 1.3 Add the `dev` dependency group (ruff, mypy, pytest, pytest-cov, moto, poethepoet, pre-commit), commit `uv.lock`, and verify `uv sync --locked` succeeds in a fresh clone
- [x] 1.4 Add `.gitignore` (Python, uv, `.venv`, coverage files, macOS, Windows, `.env`, local catalogs such as `*.sqlite`/`*.db`, test buckets), and verify `git status` is clean after `uv sync` and a test run

## 2. Checks and the one command

- [x] 2.1 Configure ruff in `pyproject.toml` (py311, line length 100, rules E F W I UP B SIM S RUF, S101 allowed in tests), and verify `uv run ruff check` and `uv run ruff format --check` pass
- [x] 2.2 Configure mypy: normal for `src/icedepot`, strict flags for `icedepot.core.*`. Verify `uv run mypy src/icedepot` passes, and that a scratch untyped function in `core/` fails it while one in `web/` does not (remove the scratch code)
- [x] 2.3 Configure pytest in `pyproject.toml` (`testpaths`, `--strict-markers`, markers `slow` and `aws`, coverage of `src/icedepot/core` with branches and missing lines). Create `tests/{unit,integration,fixtures}/`. Verify a misspelled marker fails the run
- [x] 2.4 Write `tests/conftest.py`: an autouse fixture with fake AWS credentials and AWS config files redirected under `tmp_path`, and skipping of `aws` tests unless `ICEDEPOT_TEST_BUCKET` is set. Add `tests/unit/test_isolation.py`, which checks that the fake credentials are active, that `AWS_PROFILE` is unset and that a moto S3 bucket can be created, and a sample `aws` test. Verify it is skipped without the variable and selected with it
- [x] 2.5 Add `tests/unit/test_architecture.py`, which fails when a module under `core/` imports `icedepot.web`. Verify it fails on a scratch import and passes after the scratch import is removed
- [x] 2.6 Add poe tasks `fmt`, `lint`, `type`, `test` and `check` (format check, lint, type, test, stopping at the first failure), and verify `uv run poe check` exits 0, and exits non-zero on an unformatted scratch file

## 3. Pre-commit hooks

- [x] 3.1 Add `.pre-commit-config.yaml` (ruff with fix, ruff-format, end-of-file-fixer, check-added-large-files at 1024 KB, check-merge-conflict, check-yaml, gitleaks), pinned to tags. Verify `uv run pre-commit run --all-files` passes
- [x] 3.2 Verify that gitleaks blocks a staged scratch file holding a fake AWS secret access key, and that the large-file check blocks a 2 MB scratch file (unstage and delete both afterwards)

## 4. Continuous integration

- [x] 4.1 Write `.github/workflows/ci.yml` with the jobs `check` (Linux, Python 3.11 and 3.13, every event) and `check-full` (Linux 3.12, macOS and Windows with 3.11 to 3.13, on push to `main` and on manual runs). Use read-only permissions, concurrency, setup-uv with cache, `uv sync --locked` and `uv run poe check`, with actions pinned to SHAs
- [x] 4.2 Add the jobs `audit` (pip-audit on the exported lock, pinned) and `licenses` (pip-licenses on runtime dependencies only, failing on GPL and AGPL, pinned)
- [x] 4.3 Add the job `openspec` (Node 22, `@fission-ai/openspec@2.4.1`, `OPENSPEC_TELEMETRY=0`, `openspec validate --all --strict`)
- [x] 4.4 Push the branch and verify that every job running on a pull request (`check` ×2, `audit`, `licenses`, `openspec`) is green, and that `check-full` is skipped

## 5. Agent instructions

- [ ] 5.1 Write `CLAUDE.md`: IceDepot in at most three lines with a link to `docs/SPEC.md`; requirements (uv, Node.js 22.20+ for OpenSpec, `core.symlinks` on Windows); the commands, and that `uv run poe check` must pass before any commit; the five safety rules word for word; the conventions; how to work with OpenSpec. Verify each listed command runs as written in a fresh clone
- [x] 5.2 Verify the safety rules in `CLAUDE.md` are identical to section 20 of `docs/SPEC.md` (for example with `diff` on the extracted lines)
- [x] 5.3 Fill the `context` in `openspec/config.yaml` (pointer to `docs/SPEC.md`, carry details over without dropping any, the safety rules in `CLAUDE.md` apply, plain English), and verify `openspec instructions proposal --change m0-engineering-setup --json` returns that context
- [x] 5.4 Update the repository layout in `docs/SPEC.md` section 20 to show `.agents/skills/openspec-*/` with `.claude/skills/openspec-*` as symlinks, and verify nothing else in `docs/SPEC.md` changed (`git diff --stat`)

## 6. Integration check

- [ ] 6.1 In a fresh clone, run `uv sync --locked`, `uv run poe check` and `openspec validate --all --strict`, and verify all three pass and `git status` stays clean

## Workflow follow-up

- Maintainer reviews the result; then run `/openspec-archive-change m0-engineering-setup` on the same branch, so `openspec/specs/quality-checks` and `openspec/specs/agent-instructions` exist before merge.
- Open one pull request for this change, and merge it once CI is green.
