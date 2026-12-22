# Tasks

- [x] 1. pytest-xdist in `poe check`, fixed names for the tests made from gzip data
- [x] 2. One reading of the boto3 files per test process
- [x] 3. Windows: temporary files on the runner's own disk; five tests add their rows without waiting for the disk; the large catalog is built once
- [x] 4. `.github/already-checked.sh` and both workflows; tried by hand on merged pull requests with a passed run, without one, and with other files on `main`
- [x] 5. CLAUDE.md, CONTRIBUTING.md, `docs/SPEC.md`, `docs/going-public.md`
- [x] 6. Full check, several parallel runs, and `openspec validate --all --strict` pass
