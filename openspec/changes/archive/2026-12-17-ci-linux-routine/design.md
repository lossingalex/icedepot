# Design

## Triggers

- `ci.yml`: `pull_request`, `push` to `main`, `workflow_dispatch`, and `release` with type `published`. A published release already creates its tag, so tag pushes stay out of the triggers and a release is checked once.
- `macos.yml`: `workflow_dispatch` and `release` (`published`) only.

## Jobs

- `check` (Linux 3.11 and 3.13), audit, licenses, OpenSpec and secrets run on every trigger.
- `check-full` (Windows 3.11 to 3.13 and Linux 3.12) runs only when `github.event_name` is `workflow_dispatch` or `release`.
- macOS runs Python 3.11 to 3.13 on both of its triggers. These runs are rare, and a release is the moment the platforms matter most.

## Concurrency

The group stays `<workflow>-<event>-<ref>`, so runs of different events never share a group. `cancel-in-progress` is true for `pull_request` and `push` only: a newer commit on the same pull request or on `main` cancels the run for the older commit, which saves minutes. A cancelled run on `main` leaves that older commit without a result; the newer commit is checked instead. Manual and release runs keep `cancel-in-progress: false`.

## Alternatives

- Path filters (skip CI for docs-only changes) were left out: the OpenSpec and secret-scan jobs matter for docs changes too.
- A scheduled weekly full run was left out: it would spend Windows and macOS minutes even in weeks with no change.
