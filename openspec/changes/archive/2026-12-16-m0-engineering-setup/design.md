# Design

## Context

See proposal.md (Why). The repository holds `docs/` and the OpenSpec scaffold only, so there is no code to fit around. The constraints come from `docs/SPEC.md`: section 13 (testing, CI matrix and cost plan), section 16 (open-source rules such as SPDX headers and no personal data) and section 20 (engineering setup, CLAUDE.md content, safety rules). The repository is private, so Actions minutes are limited and macOS minutes count 10 times. The maintainer works on a Mac, Claude Code works in Linux cloud sessions, and users also run Windows.

## Goals / Non-Goals

**Goals:**
- The same check passes or fails the same way on the Mac, in a cloud session and in CI.
- Nothing in the test setup can touch a real folder or a real AWS account by accident.
- The setup stays small enough to understand in one reading.

**Non-Goals:**
- No application code: the packages `cli`, `web`, `core`, `integrations` are empty except for their `__init__.py`.
- No `[project.scripts]` entry point yet. `icedepot = icedepot.cli:app` arrives with the change that makes `uvx icedepot` serve a page, so an entry point is never published that does nothing.
- No coverage gate yet: see Decision 6.

## Decisions

**1. poethepoet for the one command, not a Makefile.** `make` is not installed on Windows by default, and poe tasks live in `pyproject.toml` and run through `uv run` on every platform. Tasks: `fmt` (ruff format), `lint` (ruff check), `type` (mypy), `test` (pytest with coverage), and `check` as a sequence of `ruff format --check`, `lint`, `type`, `test` that stops at the first failure. Alternative: nox or tox. They add virtual-environment management that uv already does.

**2. One mypy run, strict only for core.** `[tool.mypy]` checks `src/icedepot` with normal settings. A `[[tool.mypy.overrides]]` block for `icedepot.core.*` turns on the strict flags one by one (`disallow_untyped_defs`, `disallow_incomplete_defs`, `disallow_any_generics`, `warn_return_any`, `no_implicit_reexport`, `strict_equality`, and the others in `--strict`), because overrides cannot set `strict = true`. Alternative: two mypy runs. Slower, and easier for them to drift apart.

**3. Test isolation in `tests/conftest.py`.** An autouse fixture:
- sets fake AWS credentials (`AWS_ACCESS_KEY_ID=testing` and the like) and `AWS_DEFAULT_REGION`;
- points `AWS_CONFIG_FILE` and `AWS_SHARED_CREDENTIALS_FILE` at paths inside `tmp_path` and removes `AWS_PROFILE`, so the developer's real profile is never read.

Tests marked `aws` skip this fixture and are skipped unless `ICEDEPOT_TEST_BUCKET` is set. pytest runs with `--strict-markers`, and `slow` and `aws` are registered in `pyproject.toml`. Tests get folders only through `tmp_path`. This puts safety rule 1 into code.

**4. Core independence as an AST test.** `tests/unit/test_architecture.py` parses every file under `src/icedepot/core/` with `ast` and fails if any of them imports `icedepot.web`. Alternative: import-linter. That is another dependency for a single rule; reconsider if more layering rules appear.

**5. Ruff configuration.** `target-version = "py311"`, line length 100, rule sets `E`, `F`, `W`, `I`, `UP`, `B`, `SIM`, `S` (security) and `RUF`. `S101` (assert) is allowed in tests only.

**6. Coverage reported, not gated, for now.** `pytest-cov` reports line and branch coverage of `src/icedepot/core` with missing lines. With an empty `core/` a `fail_under = 85` gate means nothing, so the change that adds the first core module turns the gate on. Alternative: gate now. It would pass trivially, and might fail in odd ways on an empty package.

**7. CI layout (`.github/workflows/ci.yml`).**
- Triggers: `push`, `pull_request`, `workflow_dispatch`. `permissions: contents: read`. A `concurrency` group cancels older runs of the same branch.
- Job `check` runs on every event: `ubuntu-latest` × Python 3.11 and 3.13.
- Job `check-full` runs only when `github.ref == 'refs/heads/main'` on a push, or on `workflow_dispatch`. It covers `ubuntu-latest` with 3.12, and `macos-latest` (Apple Silicon) and `windows-latest` with 3.11, 3.12 and 3.13. Together with `check`, that covers the whole matrix from the spec.
- Both jobs use `astral-sh/setup-uv` with cache, then `uv sync --locked` and `uv run poe check`.
- Job `audit` (Linux): `uv export --frozen --no-emit-project` to a requirements file, then `uvx pip-audit==<pinned> --strict -r` on it.
- Job `licenses` (Linux): `uv sync --locked --no-dev`, then `uvx pip-licenses==<pinned> --python .venv/bin/python --fail-on` a list of GPL and AGPL license names. Only runtime dependencies count, because dev tools are not distributed.
- Job `openspec` (Linux): `actions/setup-node` (Node 22), `npm install -g @fission-ai/openspec@2.4.1`, then `openspec validate --all --strict` with `OPENSPEC_TELEMETRY=0`.
- Third-party actions are pinned to a commit SHA with the version in a comment. Dependabot (added in S8) will update them.
- Alternative: one job with a dynamic matrix expression. Two plain jobs are easier to read and to switch to "full matrix on every pull request" when the repository goes public.

**8. Pre-commit.** Hooks from `astral-sh/ruff-pre-commit` (ruff with `--fix`, ruff-format), `pre-commit/pre-commit-hooks` (`end-of-file-fixer`, `check-added-large-files` with a limit of 1024 KB, `check-merge-conflict`, `check-yaml`) and `gitleaks/gitleaks`, all pinned to tags. pre-commit itself is in the dev group, so `uv run pre-commit install` sets it up. CI does not run pre-commit: the same ruff checks already run in `poe check`.

**9. Python version and package.** `.python-version` is `3.11`, the oldest supported version, so local runs catch any use of newer syntax. `requires-python = ">=3.11"`. The build backend is whatever `uv init --package` chooses (uv_build). The version is `0.1.0a1`, the first alpha that S10 publishes. Every Python file starts with `# SPDX-License-Identifier: Apache-2.0`.

**10. OpenSpec layout as generated.** OpenSpec 2.4 writes its skills to `.agents/skills/` and links `.claude/skills/openspec-*` to them with relative symlinks. Both are committed unchanged, so `openspec update` can refresh them. `docs/SPEC.md` section 20 is updated to match (the spec's "do not diverge silently" rule).

**11. OpenSpec project context.** `openspec/config.yaml` gets a short `context` and no `rules`. The context: IceDepot in one line; `docs/SPEC.md` is the reference for context, roadmap and decisions, and its details are carried into specs without dropping any; the safety rules in `CLAUDE.md` apply to every change; artifacts in plain English. Per-artifact rules are added only when a real need shows up.

## Risks / Trade-offs

- [Symlinked skills do not work on a Windows clone without `core.symlinks`] → The maintainer works on macOS and Linux. Note it in CLAUDE.md for Windows contributors.
- [The gitleaks pre-commit hook builds with Go on first run, which is slow] → It runs once per machine and is cached. The `gitleaks-docker` hook is the fallback if the Go build fails on some machine.
- [macOS and Windows problems show up only after merge to `main`] → Accepted for the private phase, to save minutes (section 13). Run the workflow by hand before merging a change that touches file system or platform code.
- [Node.js is needed only for the OpenSpec CLI] → CI installs it in its own job. CLAUDE.md names it as a development requirement next to uv.
- [pip-audit fails on a new advisory that has no fix yet] → It fails loudly on purpose. Accept a specific advisory with `--ignore-vuln`, giving a reason in the commit.

## Migration Plan

None: there is nothing in place to migrate. To roll back, revert the pull request.
