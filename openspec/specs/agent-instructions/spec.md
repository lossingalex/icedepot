# agent-instructions Specification

## Purpose

Defines the written rules that Claude Code and human contributors read before changing IceDepot, so that every change follows the same commands, safety rules, conventions and OpenSpec workflow.

## Requirements

### Requirement: CLAUDE.md at the repository root
The repository SHALL have a short `CLAUDE.md` at its root that says what IceDepot is in at most three lines and points to `docs/SPEC.md` for the plan and decisions.

#### Scenario: New session
- **WHEN** Claude Code starts a session in the repository
- **THEN** it reads `CLAUDE.md`, which names IceDepot's purpose and links `docs/SPEC.md`

### Requirement: CLAUDE.md lists the commands
`CLAUDE.md` SHALL list the project commands (`uv sync`, `uv run poe check`, `uv run pytest`, `uv run ruff check`, `uv run mypy src/icedepot/core`, `openspec validate --all --strict`) and SHALL state that `uv run poe check` must pass before any commit.

#### Scenario: Before committing
- **WHEN** an agent is about to commit
- **THEN** `CLAUDE.md` tells it to run `uv run poe check` first and to commit only if it passes

#### Scenario: Commands stay true
- **WHEN** a command listed in `CLAUDE.md` is run in a fresh clone after `uv sync`
- **THEN** it runs as written

### Requirement: CLAUDE.md states the safety rules word for word
`CLAUDE.md` SHALL contain the five safety rules from section 20 of `docs/SPEC.md` word for word, under a heading that says the app moves people's only copies.

#### Scenario: Rules match the plan
- **WHEN** the safety rules in `CLAUDE.md` are compared with section 20 of `docs/SPEC.md`
- **THEN** the five rules are identical, in the same order

### Requirement: CLAUDE.md states the conventions
`CLAUDE.md` SHALL state the conventions: core has no web imports; every feature is a core function, then a test, then a CLI command, then a web page; no new dependency without saying why; web assets are vendored only; Conventional Commits; every Python file starts with `# SPDX-License-Identifier: Apache-2.0`.

#### Scenario: New dependency
- **WHEN** an agent wants to add a dependency
- **THEN** `CLAUDE.md` tells it to say why in the change

### Requirement: CLAUDE.md states how to work
`CLAUDE.md` SHALL state the workflow: one milestone at a time; each story or task is one OpenSpec change in its own pull request (propose, wait for the maintainer's review, apply, archive on the same branch before merge); behaviour lives in `openspec/specs/`, the plan and decisions in `docs/SPEC.md`; `openspec/specs/` is never edited by hand outside an archive.

#### Scenario: Proposal written
- **WHEN** an agent has written a change proposal
- **THEN** `CLAUDE.md` tells it to stop and wait for the maintainer's review before applying it

#### Scenario: Behaviour change
- **WHEN** an agent wants to change how IceDepot behaves
- **THEN** `CLAUDE.md` tells it to do so through an OpenSpec change, not by editing `openspec/specs/` directly

### Requirement: OpenSpec project context
`openspec/config.yaml` SHALL give every OpenSpec workflow a project context that points to `docs/SPEC.md` for context, roadmap and decisions, and to the safety rules in `CLAUDE.md`, and that asks artifacts to carry over the details of `docs/SPEC.md` without dropping any.

#### Scenario: New proposal
- **WHEN** an agent runs `openspec instructions proposal --change <name> --json`
- **THEN** the returned context names `docs/SPEC.md` and the safety rules
