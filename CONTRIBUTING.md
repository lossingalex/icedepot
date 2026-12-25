# Contributing to IceDepot

Thanks for your interest. IceDepot handles people's only copies of their photos and files, so every change goes through the same checks and the same review, whoever writes it.

## How IceDepot is built

IceDepot is built with AI coding agents, using [OpenSpec](https://github.com/Fission-AI/OpenSpec) for spec-driven development. What the app does is in [`openspec/specs/`](openspec/specs/); the plan and decisions are in [`docs/SPEC.md`](docs/SPEC.md). Every change follows the workflow below, whoever writes it.

## Set up

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.11.5+ by itself) and, for the specs, Node.js 22.20+ with the OpenSpec CLI.

```sh
uv sync                                   # Python, the package and all dev tools, from uv.lock
uv run pre-commit install                 # ruff and gitleaks on every commit
npm install -g @fission-ai/openspec@latest  # or: brew install openspec
```

On Windows, enable symlinks before cloning (`git config --global core.symlinks true`).

## Run the app

```sh
uv run icedepot                       # start the local web interface and open it in the browser
uv run icedepot serve --no-browser    # print the link only
uv run icedepot --help                # all commands
```

The server listens on 127.0.0.1 and ::1 only, port 4233 if it is free. The printed link carries a token of its own; without it, every page answers 403.

## Checks

Run this before every commit and pull request. CI runs exactly the same command:

```sh
uv run poe check                    # format check, lint, type check, tests
openspec validate --all --strict    # specs and open changes
```

The tests run side by side, one process per CPU core. `uv run pytest` runs them in one process, which is easier to debug.

macOS checks run in their own workflow. GitHub often has no free Mac, so a pull request may be merged while they wait, when all other checks pass and no macOS check has failed. Follow their result after the merge, and re-run the macOS workflow if GitHub dropped it.

Tests never touch a real folder or a real AWS account: they use temporary folders and moto. Tests marked `aws` run against a real bucket only when you set `ICEDEPOT_TEST_BUCKET`.

## How to propose a change

Every change to behaviour is an OpenSpec change, in its own pull request:

1. **Propose:** create a change (`openspec new change <name>`, or `/openspec-propose` in Claude Code) with a proposal, delta specs, a design and tasks.
2. **Review:** the maintainer reviews the proposal before any code is written.
3. **Apply:** implement the tasks (`/openspec-apply-change`), with tests.
4. **Archive:** before merge, archive the change (`/openspec-archive-change`) so `openspec/specs/` describes what `main` does.

Small fixes that change no behaviour (typos, docs, tooling) can skip the proposal.

### Changing the bucket layout

The bucket layout and manifest format are a public, versioned spec: people must be able to recover their files without IceDepot. A change to them needs an OpenSpec change that says how archives written with the old layout stay readable, and it bumps the layout version.

## Safety rules

Read the five safety rules in [`CLAUDE.md`](CLAUDE.md#safety-rules-this-app-moves-peoples-only-copies) before writing code. In short: the app never deletes, moves or trashes a local file, never overwrites archived originals, never handles AWS secrets, and makes no network calls except to AWS.

## Conventions

- [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`, `chore:`, `test:`, `ci:`.
- Every Python file starts with `# SPDX-License-Identifier: Apache-2.0` (a test checks this).
- No new dependency without saying why in the change.
- No personal data in the repository: generated or openly licensed fixtures only, fake bucket names and account IDs (`123456789012`).

## Reporting

- Bugs and ideas: [open an issue](https://github.com/lossingalex/icedepot/issues/new/choose).
- Security problems: never in a public issue. See [SECURITY.md](SECURITY.md).
- Conduct: see [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
