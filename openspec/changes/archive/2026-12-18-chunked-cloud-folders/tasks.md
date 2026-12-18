# Tasks

## 1. Core

- [x] 1.1 `core/chunks.py`: chunk size range, `split` in scan order by bytes to download, files already archived left out
- [x] 1.2 `refresh` and `wait_for_space` (poll, tell once, stop), never removing anything
- [x] 1.3 `carry_out_in_chunks`: wait, hash, plan, carry out per chunk as its own batch; Ctrl+C and stop end the run
- [x] 1.4 `unread_plan` for the upper-bound estimate

## 2. Command line and page

- [x] 2.1 `icedepot archive --chunked` and `--chunk-size`, dry run, question, waiting text, per-chunk summary, snapshot per chunk, totals and report
- [x] 2.2 Hint to use `--chunked` when the cloud-only files do not fit (command and page)

## 3. Tests and docs

- [x] 3.1 Tests: splitting, waiting with a fake disk and clock, chunked run in moto, carrying on, Ctrl+C, CLI output
- [x] 3.2 README and CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
