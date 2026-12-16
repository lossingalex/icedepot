# Design

## Context

See proposal.md, Why. The `check` job (Linux, Python 3.11 and 3.13) runs for every event; `check-full` (macOS and Windows, Python 3.11 to 3.13, plus Linux 3.12) runs only on pushes to `main` and manual runs.

## Goals / Non-Goals

**Goals:** one CI run per push to a pull request; fewer macOS runners requested on `main`; keep macOS and Windows coverage on every merge.

**Non-Goals:** changing what the checks do; running macOS on pull requests (that waits until the repository is public).

## Decisions

- **Triggers:** `push` limited to `branches: [main]`, plus `pull_request` and `workflow_dispatch`. Alternative: keep `push` for all branches and skip when a pull request exists. GitHub has no simple way to know that inside the workflow, and branches without a pull request do not need CI.
- **macOS on `main`:** one job with Python 3.13, the newest supported version. macOS-specific bugs come from the platform (file names, permissions, Photos), not from the Python minor version, and 3.11 and 3.12 are still tested on Linux and Windows. Alternative: keep three jobs and add a scheduled retry. That spends more minutes and still fails when no runner is free.
- **Manual runs keep the full matrix**, so the maintainer can check all macOS versions before a release.
- **Matrix shape:** the `check-full` matrix is built from an expression, so pushes to `main` get macOS 3.13 only and manual runs get macOS 3.11 to 3.13. Alternative: two separate macOS jobs. That duplicates the steps.

## Risks / Trade-offs

- [The single macOS job can still be left in the queue when GitHub has no capacity] → The run shows the macOS job as cancelled, not as a test failure. Re-run that one job from the Actions page. Fewer requested runners make this less likely.
- [A bug that only shows on macOS with Python 3.11 or 3.12 is missed on merge] → Run the workflow by hand before a release.
