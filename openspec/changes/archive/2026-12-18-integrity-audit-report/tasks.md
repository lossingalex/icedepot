# Tasks

## 1. Core

- [x] 1.1 `core/audit.py`: list the bucket, read the manifests and the catalog's records of the bucket, compare them, group the findings into problems and notes
- [x] 1.2 Optional object check with HeadObject (metadata only)
- [x] 1.3 Tests with moto: a clean archive, each kind of finding, nothing written to the bucket or the catalog

## 2. Command line and page

- [x] 2.1 `icedepot audit` with `--check-objects` and `--json`, exit code 1 on a problem
- [x] 2.2 Web page `/audit` with a CSRF-protected button, run as the server's one run, and a link from the home page
- [x] 2.3 README and SPEC pointers where the commands and pages are listed

## 3. Checks

- [x] 3.1 `uv run poe check` and `openspec validate --all --strict`
