# CLAUDE.md

IceDepot copies photos and files from a computer into Amazon S3 Glacier Deep Archive, verifies them, and tells the user which local copies are safe to delete. It never deletes local files itself.
Thumbnails and previews stay in normal S3 storage, so the archive can be browsed and searched without restoring anything.
One Python package, started with `uvx icedepot`. The plan, roadmap and decisions are in [docs/SPEC.md](docs/SPEC.md).

## Requirements

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.11.5+ by itself).
- Node.js 22.20+ for the OpenSpec CLI: `npm install -g @fission-ai/openspec@latest` (or `brew install openspec`).
- On Windows, clone with `git config --global core.symlinks true`: `.claude/skills/openspec-*` are symlinks to `.agents/skills/`.

## Commands

| Command | What it does |
|---|---|
| `uv sync` | Set up: Python, the package and all dev tools, from `uv.lock` |
| `uv run poe check` | **The one command**: format check, lint, type check, tests. CI runs exactly this |
| `uv run pytest` | Tests in one process, with coverage of `core/` (`-m "not slow"` to skip slow tests, `-n auto` for one process per CPU core, as `poe check` does) |
| `uv run ruff check` | Lint (`uv run poe fmt` formats the code) |
| `uv run mypy src/icedepot/core` | Type check core (strict); `uv run mypy` checks all of `src/icedepot` |
| `openspec validate --all --strict` | Validate the specs and open changes |
| `uv run pre-commit install` | Once per clone: ruff and gitleaks run on every commit |

`uv run poe check` must pass before any commit. Commit only if it passes.

Tests marked `aws` use a real bucket and run only when `ICEDEPOT_TEST_BUCKET` is set. Everything else runs against moto and temporary folders.

## Safety rules (this app moves people's only copies)

1. Tests and development runs use temporary folders and moto. Never a real user folder and never a real AWS account, unless the maintainer has set `ICEDEPOT_TEST_BUCKET`.
2. No code path deletes, moves or trashes a local file. The app only reads local files: it copies them to the archive and makes thumbnails. Removing local copies is done by the user, outside the app. Two exceptions, both for IceDepot's own copies: the Apple Photos import removes the copies it exported itself into its own staging chunk folder, once each is verified in the archive (never anything in the Photos library or elsewhere on disk), unless the user passes `--keep-staging`; and the copies of previews that IceDepot downloaded into the `previews` folder of its app data folder are removed, least recently used first, to keep them within the limit in Settings (never another file there, and nothing in the bucket).
3. No code path overwrites or deletes an object under `data/`, except the admin delete feature, which always asks the user to confirm first.
4. Never ask for, print, log or store AWS secrets. Credentials come from the boto3 chain only.
5. No network calls except to AWS endpoints. All web assets are vendored.

## Conventions

- Core has no web imports (a test checks this).
- Every feature is a core function with tests, then a CLI command, then a web page.
- No new dependency without saying why in the change.
- Web assets are vendored only: no CDN, no network calls from the page.
- Every Python file starts with `# SPDX-License-Identifier: Apache-2.0`.
- Conventional Commits: `feat:`, `fix:`, `docs:`, `chore:`, `test:`, `ci:`.
- No personal data in the repository: generated or openly licensed fixtures only; fake bucket names and account IDs (`123456789012`).

## How to work

- One milestone at a time (roadmap in `docs/SPEC.md`, section 14). Stop at each exit criterion for the maintainer's review.
- Each story or task is one OpenSpec change in its own pull request:
  1. `/openspec-propose`, then **stop and wait for the maintainer's review**.
  2. `/openspec-apply-change` once approved.
  3. `/openspec-archive-change` on the same branch before merge, so `openspec/specs/` always describes what `main` does.
- Behaviour lives in `openspec/specs/`; the plan and decisions live in `docs/SPEC.md`. Update `docs/SPEC.md` in the same pull request only when the plan itself changes. Do not diverge silently.
- Never edit `openspec/specs/` by hand outside an archive. Change behaviour through an OpenSpec change.
- GitHub settings and the steps to make the repository public are in `docs/going-public.md`. Follow it when asked to go public.
