# Tasks

## 1. Workflows

- [x] 1.1 `ci.yml`: add `release` (`published`) to the triggers; run `check-full` only on manual and release runs; cancel in-progress runs for `pull_request` and `push`; update the header comment
- [x] 1.2 `macos.yml`: trigger on manual runs and published releases only; Python 3.11 to 3.13 on both; update the header comment

## 2. Plan

- [x] 2.1 Update the CI matrix line in `docs/SPEC.md` section 13 and the "Done means" line

## 3. Verify

- [x] 3.1 The workflow files parse as YAML and each job condition gives the expected result for every trigger
- [x] 3.2 `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Actions could not run on this pull request (the private repository's monthly minutes were used up), so the workflows were checked by reading them and by parsing them as YAML.
- Once Actions runs again: a pull request gets one `ci.yml` run per push with Linux jobs only, a push to `main` starts `ci.yml` with Linux jobs only and no `macos.yml` run, and a manual run lists the Windows and macOS jobs.
