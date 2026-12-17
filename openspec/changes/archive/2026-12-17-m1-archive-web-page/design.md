# Design

## Shape

```
web/archive.py  routes, one ArchiveRunner per server, worker threads, templates
      │  calls
core/archive_job.py  ArchiveJob: prepare() and upload(), structured state, no printing
      │  uses
scanner, plan, cost, marker, readme, archive.carry_out, report, snapshot, awake, catalog
```

**Core job (`core/archive_job.py`).** `ArchiveJob` holds one run's state behind a lock: phase (`scanning`, `hashing`, `planned`, `uploading`, `finishing`, `done`, `failed`, `stopped`), counters for hashing and upload progress, the scan, hashes, plan, estimate, archive result, report, warnings and the error text. Two methods do the work and are called from a worker thread:

- `prepare(overview)`: scan, hash (inside keep-awake), plan with the read-only catalog, then the estimate. The region comes from the signed-in connection when the overview says it is ready, else from `local_region()` (the same order the CLI dry run uses). Bucket name and readiness are kept for the confirm button. No AWS write, no catalog write.
- `upload(overview)`: fresh overview; sign-in and bucket-health checks; `marker.check`; `marker.acquire`; then, inside keep-awake and `held.keep_alive()`, `readme.ensure`, `archive.carry_out` with a progress callback and the stop check, the report with `record_confirmations`, and `snapshot.save`; finally `held.release(catalog_info(...))`. Every outcome that the CLI prints becomes a field or a warning line.

The web layer only starts threads and renders state. A snapshot of state for the template is taken under the job's lock (`job.view()`), so a page never reads a half-updated list.

`local_region()` and `catalog_info()` move from `cli/main.py` into the core job module; the CLI imports them, so one copy decides both.

**Stop.** `carry_out` gets `stop: Callable[[], bool] | None`. It is checked before each entry; when true the loop ends with `interrupted = True`, exactly like the `KeyboardInterrupt` branch, so the manifest and batch are finished the same way. Hashing has a progress callback already; the job's callback raises its own `Stopped` exception when asked, which `prepare` catches. A plan has written nothing, so stopping it simply drops it.

**One run at a time.** `ArchiveRunner` (web) keeps the current job and its thread. `start_plan` and `start_upload` refuse while a thread is alive. A finished job stays shown until a new plan replaces it.

**Keep-awake in threads.** On Windows the execution state belongs to the calling thread, so `awake.keep_awake()` is entered inside the worker thread, around hashing and around the upload. Blocks are not nested.

## Pages

- `GET /archive`: form (folder, collection, CSRF), "Browse folders" link, and on macOS a "Choose in Finder" form. Redirects to `/archive/run` while a job is running.
- `GET /archive/browse?path=`: lists subfolders with `os.scandir`, names only, hidden folders (dot names) left out, sorted case-insensitively. Defaults to `Path.home()`.
- `POST /archive/pick` (macOS only): runs `osascript -e 'POSIX path of (choose folder ...)'` with a list of arguments and a timeout, then redirects to `/archive?folder=...`. Exit status other than 0 (cancel) redirects without a folder.
- `POST /archive/plan`, `POST /archive/upload`, `POST /archive/stop`, `POST /archive/reset`.
- `GET /archive/run`: the job page. While running it carries `<meta http-equiv="refresh" content="2">`; CSP does not restrict meta refresh, and no script is needed.
- `GET /archive/note`: the note text from `report.note_text`, as `text/plain` with `Content-Disposition: attachment; filename="where-did-my-files-go.txt"`. IceDepot writes no file: the browser saves it where the user chooses.

Folder paths come from the user on their own computer and are only read (scan, hash, listing), the same as the CLI argument. All templates escape output (Jinja2 autoescape).

## CSRF

`csrf_token(settings)` is an HMAC-SHA256 of a fixed label with the launch token as key, hex. The middleware cannot read form bodies cheaply, so each POST route depends on a small FastAPI dependency that reads the `csrf` form field and compares it with `secrets.compare_digest`, answering 403 when it is wrong. Together with the SameSite=Strict cookie and the Origin check, a cross-site form post cannot succeed.

## Tests

- Core job: moto bucket with the checksum emulation already used by the CLI tests, temporary folders, `ICEDEPOT_DATA_DIR` under `tmp_path`. Covers prepare (counts, estimate, no writes), upload (archived, verified, report safe, snapshot saved, lock released), not signed in, bucket problem, lock busy, stop during hashing and between files, not enough space.
- `carry_out` stop check.
- Web: TestClient with fake overviews and an injected runner that runs jobs synchronously (a `start` function), so tests do not race threads; one test runs the real thread and waits for it. Covers each page, CSRF refusal, one run at a time, browse listing and errors, macOS picker with a fake `osascript`, note download headers.
