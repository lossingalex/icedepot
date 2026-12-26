# IceDepot: Project Spec v0.1

| | |
|---|---|
| Maintainer | Alex Lossing (@lossingalex) |
| Status | Draft v0.1, written 2026-12-09 from the storage and architecture discussion. Renamed from Frostbox to IceDepot on 2026-12-10. Pre-build review applied on 2026-12-10 (changes listed in section 21). No local deletes from 2026-12-16 (section 22) |
| What it is | Open-source app to copy files into AWS S3 Glacier Deep Archive, verify them, then browse, search and preview them (thumbnails and video previews) without restoring, and get them back when needed |
| Platforms | macOS first, Windows compatible. No mobile app; a phone on the home Wi-Fi can add and view photos in its browser (2026-12-25) |
| Stack | Python 3.11.5+, packaged with uv (`uvx icedepot`), local web interface |
| License (planned) | Apache-2.0 |

---

## 0. Summary

- **An archive manager, not a backup app.** Files are copied from the Mac (or out of Apple Photos / iCloud) into Deep Archive and verified; the user then deletes the local copies, because the app itself never deletes, moves or trashes a local file. Arq and similar tools copy what is still on the drive; IceDepot is for what you no longer want on the drive.
- **Browse without restoring.** Every photo and video gets a thumbnail and preview stored in normal S3 storage. The archive can be scrolled, searched and previewed instantly, while the originals sit in Deep Archive at about $1 per TB per month.
- **Your files stay plain.** One S3 object per file, original names and folders kept, a public spec for the bucket layout, and a README in the bucket. Anyone can recover the files with the AWS console or CLI even if IceDepot disappears.
- **Cost-aware by design.** Every upload and restore shows its cost first. Restores are grouped in a basket, default to the cheapest tier, and stay within the free 100 GB of monthly download where possible.
- **Simple to run and maintain.** One Python package on PyPI, started with `uvx icedepot`. No code signing, no installer, no build step for the interface.

---

## 1. Context and problem

**Typical situation.** Consumer cloud plans such as Google One and iCloud fill up with years of family photos and videos. A large part of that content is archive: kept for history, rarely opened. Moving to a bigger plan costs far more per terabyte than cold storage.

**Where IceDepot fits.**
- Everyday browsable archive: any cloud drive the user already likes.
- Second, ultra-cheap copy: AWS S3 Glacier Deep Archive in the user's own AWS account. This is what IceDepot manages.

**Why build something.** Existing tools fall into a few groups, and none does archiving well:

| Group | Examples | What is missing for this use case |
|---|---|---|
| Backup apps | Arq, MSP360 Backup, rustic | Built to copy what is on the drive. Deleted files survive only in old backup records. Data is packed and encrypted, so it can only be read through the app. File names only, no previews. |
| S3 file browsers | Cyberduck, Mountain Duck, Transmit, ForkLift, S3 Files, Transfer Deck | Can change storage class and restore, but no catalog, no thumbnails for archived files, no cost guardrails, no "archive, verify, then safe to delete" flow. |
| Visual S3 browsers | S3 Manager (Pixegram) | Thumbnails come from partial downloads, which cannot work on Deep Archive objects. |
| Archive scripts | Froster, glacier_deep_archive_backup | Command line only, research or backup oriented. |
| AWS Storage Browser for S3 | Open-source React component | Does not support Glacier Flexible Retrieval or Deep Archive. |

**The gap:** an archive-first tool with a thumbnail catalog that works while the originals are frozen, a restore basket with cost and waiting time, checksum verification, and an "archive, verify, then safe to delete" flow.

---

## 2. Goals and non-goals

**Goals**
1. Copy files and folders to Deep Archive safely and verify every file, so the user knows exactly which local copies are safe to delete. The app never deletes local files: the user does, outside the app.
2. Browse, search and preview the whole archive instantly, without any restore.
3. Get files back with a clear cost and time estimate, an email when ready, and integrity checks on download.
4. Keep the archive readable without IceDepot (open bucket layout, plain objects, bucket README).
5. Run well on macOS; run correctly on Windows.
6. Be easy to install, contribute to and maintain as a one-person open-source project.

**Non-goals (for now)**
- Backup or sync of live folders, snapshots, versioned history of changing files.
- Mobile apps. (A small page for a phone on the home Wi-Fi exists since 2026-12-25: `openspec/specs/phone-access`.)
- Multi-user accounts, sharing workspaces, hosted storage.
- Other storage providers (pCloud, Backblaze B2, Google Cloud). Possible later behind a small interface.
- Client-side encryption of archived files in v1 (see open questions).

---

## 3. Users and key stories

**Primary user:** a person who has or can create an AWS account, not necessarily technical, who wants to free space on a Mac or in iCloud/Google and keep memories safe and findable.

**Secondary user (read-only):** a family member who needs to find or recover files later, possibly without the app.

| # | Story | Release |
|---|---|---|
| S1 | I select a folder of 2015-2019 photos and videos, see the upload cost, archive it, and after verification the report tells me which originals are safe to delete, with a note explaining where they went. I delete them myself; the app never does. | v0.1 |
| S2 | I scroll a timeline of all archived photos and play a short preview of a 2019 Koh Samui video, without restoring anything. | v0.2 |
| S3 | I search "samui 2019 mp4" or filter by date range and camera, and get results in under a second. | v0.2 |
| S4 | I add 40 photos to a restore basket, see "about $0.05, ready within 48 hours", get an email when ready, and download them with checksums verified. | v0.3 |
| S5 | On the Mac, I pick Apple Photos albums or a date range, export the originals with full metadata (downloading from iCloud where needed), archive them, and the app adds them to a Photos album "IceDepot: archived" so I can delete them myself. | v0.5 |
| S6 | My family opens the README in the bucket and can recover files with the AWS console if I am not available. | v0.1 |
| S7 | Once a quarter, the app restores one random small file in Bulk mode to prove the archive still works (a few cents). | After 1.0 |
| S8 | As the maintainer, I can switch the repository from private to public on any day without cleanup: license, notices and community files are already in place, and no secret or personal file was ever committed. | M0 |
| S9 | As the maintainer (and as Claude Code), every change goes through the same checks: one command to set up, lint, type-check and test, the same checks in CI, and a CLAUDE.md that states the rules. | M0 |
| S10 | As a user, I install a tagged release with `uvx icedepot`, published from CI without any stored token. | M0 (first alpha) |

---

## 4. Feature scope

Priority: **Must** (needed for 1.0), **Should** (planned for 1.0 if time allows), **Could** (after 1.0), **Won't** (out of scope).

### 4.1 Archive (copy to storage)
| Feature | Priority | Notes |
|---|---|---|
| Archive flow: scan, hash, deduplicate, thumbnail, upload, verify, report | Must | The app never deletes, moves or trashes a local file (safety rule 2): local files are only read. The report lists the files and folders that are verified and unchanged since hashing (size and modified time checked again), so the user can delete them safely outside the app. |
| "Where did my files go" note | Must | The report can be saved as a plain text note (date, bucket, key prefix, how to restore), where the user chooses, to keep next to the files they delete. Idea taken from Froster. |
| Duplicate detection by SHA-256 before upload | Must | A file already in the archive is not uploaded again. Its path is recorded in the catalog and manifest as an alias of the existing object, so it can be found under both paths. Duplicates inside the batch are reported. |
| Upload cost and size preview before starting | Must | Includes request fees and the 180-day minimum warning. |
| Small-file packs: files under 1 MB in a folder bundled into ZIP packs | Could | Deferred to after 1.0 on 2026-12-10. The saving is small: 100,000 small files cost about $5 once in upload requests and about $0.02 a month in overhead. Packs add complexity to the riskiest part of the app and make files less plain. The `_packs/` prefix stays reserved. |
| Ignore rules (.DS_Store, ._*, Thumbs.db, desktop.ini, temp files) and size or type filters | Must | The built-in list always applies. The user adds names, types and sizes in Settings (26). |
| Resumable uploads (multipart, persistent job queue) | Must | Survives app restart and network drops. |
| Never overwrite an archived object | Must | Same key and same SHA-256: skip. Same key with different content: store it with a ` (2)` suffix and report it. |
| Dry run (`--dry-run` and a button in the interface) | Must | Full scan, duplicate check and cost estimate. Nothing uploaded, nothing moved. |
| Keep the computer awake while jobs run | Must | `caffeinate` on macOS, SetThreadExecutionState on Windows. |
| Pause, resume, bandwidth limit | Should | v0.5. |
| Background mode so uploads continue after closing the browser tab or terminal | Should | v0.5: macOS LaunchAgent, Windows scheduled task. Until then the app runs in the foreground: closing the browser tab is fine, closing the terminal pauses the jobs, and they resume on the next start. |
| Scheduled uploads (for example at night) | Could | |
| Watch folder ("inbox"): anything dropped there gets archived after N days | Could | |

### 4.2 Thumbnails and previews
| Feature | Priority | Notes |
|---|---|---|
| Photo grid thumbnail (256 px WebP) for JPEG, PNG, HEIC, WebP, TIFF | Must | Pillow for JPEG, PNG, WebP, TIFF. HEIC through macOS Quick Look, on macOS only (no GPL code: see 6). |
| Photo preview (512 px WebP, or 1024 px when chosen) for the viewer | Must | Configurable per archive: thumbnails only, or thumbnails plus previews of either size (512 px by default). Archives from before 2026-12-19 hold 1600 px previews, still shown. |
| Video poster frame (WebP) for MP4, MOV (including iPhone HEVC) | Must | macOS Quick Look on macOS; on Windows and Linux an ffmpeg the user installed (or the opt-in `video` extra), run as a separate process. |
| Video preview clip (480p, H.264 MP4, the first 5 s, or 10 s when chosen) playable without restore | Should | About 1 MB per video (2 MB for 10 s). Off or on per batch. |
| RAW photos (DNG, CR2, NEF, ARW) | Should | rawpy (optional extra) or the embedded JPEG preview. Dropped until there is a real need (26). |
| Live Photos and bursts kept together | Should | Via Apple Photos import metadata. |
| PDFs: first-page thumbnail, and a preview at the photo preview size | Should | Drawn by pypdfium2 (PDFium) in a separate process. Done 2026-12-19 (25). |
| Icons by file type for files with no thumbnail, one for unknown types | Should | IceDepot's own SVGs. Done 2026-12-19 (25). |

### 4.3 Browse and search
| Feature | Priority | Notes |
|---|---|---|
| Folder view (folders of the archive) | Must | As thumbnails or as a tree of the whole archive. Folders and files can be ticked together. A folder opens in the AWS console, where its files really are in S3 (2026-12-26). |
| Move files and folders into other folders | Should | Decided 2026-12-23: sorting only. It changes where IceDepot shows a file and where a restore saves it; the object keeps its key. Recorded in the bucket (7). Empty folders can be made to sort files into; they are recorded the same way. |
| Library: grid with a full screen viewer (photos, video previews) | Must | Decided 2026-12-22: gallery and timeline are one page, the Library, grouped by month. |
| Timeline by capture date (EXIF / video metadata, fallback file date) | Must | |
| Full-text search on name, path, tags, notes (SQLite FTS5) | Must | |
| Filters: date range, type, size, camera, folder, restore status | Must | |
| Tags, notes, favorites | Should | Stored in the catalog, backed up to S3. Dropped until there is a real need (26). |
| Saved searches / smart albums | Should | Dropped until there is a real need (26). |
| Map view from GPS and offline place names | Could | Offline reverse geocoding (no data leaves the Mac). |
| Duplicate finder across the archive | Could | After 1.0. |
| AI search ("beach photos 2019", "birthday cake") from captions or image embeddings | Could | Opt-in. Local model by default; cloud model only with explicit consent. |
| Face grouping | Won't (for now) | Privacy-sensitive; revisit later, local-only if ever. |

### 4.4 Restore
| Feature | Priority | Notes |
|---|---|---|
| Restore basket: add files, folders or search results | Must | |
| Cost and time estimate per basket (Bulk 48 h default, Standard 12 h) | Must | Includes temporary copy days and download fees beyond the free 100 GB per month. |
| Restore requests, status tracking, expiry of the temporary copy | Must | |
| One email per basket when it is ready | Must | The app does not need to stay open during the wait. S3 sends one restore-completed event per object, so the events are grouped before the email goes out (see 5.3). |
| Download to a chosen folder with SHA-256 verification | Must | |
| Free-download mode: split large restores across months to stay under 100 GB per month | Should | v0.3. |
| Share a restored file with family through a temporary link | Should | S3 presigned URL, for a restored file or a preview. Each link is signed with its own short `IceDepotUser` session that can only read that one object, so it lasts 1 to 12 hours (the role allows 12-hour sessions; stacks made before M3 allow 1 hour) and ends sooner when the restored copy expires first. The interface shows the real expiry time. Built in M3 (change `m3-share-links`). |
| Restore drill: quarterly random small restore to prove the archive works | Could | A few cents per drill. After 1.0. |
| Delete from the archive | Should | v1.0. Admin role only. Removes the object, its linked thumbnails and previews under `_thumbs/`, and its catalog entry. Always asks the user to confirm first, showing what will be deleted and the 180-day early-deletion charge. A whole folder or ticked files can be deleted at once; a file that is in another folder too stays, and the archived copy goes with its last place. |

### 4.5 Sources and integrations
| Feature | Priority | Notes |
|---|---|---|
| Local folders and external drives | Must | |
| Cloud-synced folders (iCloud Drive, Google Drive for desktop): detect cloud-only files and Google pointer files | Must | See 5.5. v0.1 detects, warns and estimates the disk space needed. |
| Chunked mode for cloud-synced folders: download, archive and verify a few GB at a time | Should | v0.5. Needed when the folder is larger than the free disk space. Between chunks the app pauses while the user frees space; it never removes local files itself. |
| Apple Photos import on Mac via osxphotos | Should | Export originals with metadata, `--download-missing` from iCloud, then add archived items to a Photos album for manual deletion. |
| iCloud for Windows photos folder as a source | Should | Dropped until there is a real need (26). |
| Second copy to another provider (for example pCloud via rclone) and per-file copy status | Could | |

### 4.6 Operations, safety and trust
| Feature | Priority | Notes |
|---|---|---|
| Guided AWS setup (one CloudFormation stack) | Must | See section 9. |
| Bucket health check (public access blocked, lifecycle rules, events, encryption, overwrite protection) | Must | Shown on the health page; the overview has one line. |
| 90-day sign-in (`aws login` sessions of up to 90 days; admin still needs a recent MFA sign-in, how recent is the user's choice since 2026-12-26, see 27) | Should | Later change in M1. See 10.1. |
| Optional access-key sign-in for the everyday IAM user | Could | Backlog, decide later. See 10.1 for the trade-offs. |
| Catalog snapshot to S3 after every session; rebuild catalog from the bucket | Must | |
| Use from several computers: pull the newest catalog snapshot on start, one writer at a time | Must | See 8.1. |
| Bucket README for family and future you | Must | |
| Cost dashboard (stored GB, monthly estimate, projection) | Could | From the catalog; actual billing data optional. After 1.0. |
| Integrity audit report (objects vs catalog vs manifests) | Should | v1.0. |
| Export catalog to CSV / JSON; static offline HTML gallery of thumbnails | Could | |
| Optional client-side encryption | Could | Trade-off with plain readability. |
| English and French interface | Could | |
| Telemetry | Won't | None, ever. |

---

## 5. Core flows

### 5.1 Archive
1. **Select:** pick folders through the app's own folder browser or a native picker (macOS `choose folder` dialog, Windows folder dialog).
2. **Scan:** list files, apply the built-in ignore rules and the user's own (names, types, sizes), read size and dates. Flag cloud-only files and skip Google pointer files (see 5.5).
3. **Hash:** SHA-256 for every file; mark duplicates already in the catalog.
4. **Estimate:** show file count, size, upload request fees, monthly storage cost and the 180-day minimum reminder. User confirms.
5. **Thumbnail:** generate thumbnails, previews and media metadata (capture date, size, camera, GPS, duration).
6. **Upload:** originals to `data/` as `DEEP_ARCHIVE` with a full-object CRC checksum that S3 verifies on arrival, and the SHA-256 in the object metadata; thumbnails to `_thumbs/` as `STANDARD`.
7. **Verify:** read back every object with HeadObject and compare its size, full-object checksum and `icedepot-sha256` with the local values; write the batch manifest to `_manifests/`.
8. **Report:** files archived, duplicates skipped, failures (left in place), monthly cost added. Update the catalog and snapshot it to S3.
9. **Safe to delete:** for each verified file, check that its size and modified time have not changed since hashing, and list it as safe to delete; a folder is safe to delete only when all its files are. The list can be saved as a "where did my files go" note. The app never deletes, moves or trashes local files: the user removes them outside the app.

### 5.2 Browse and search
All reads come from the local catalog and the `_thumbs/` objects (cached locally after first view, 5 GB at most unless the user chooses another limit in Settings). No restore is needed for anything in this flow.

### 5.3 Restore
1. Add items to the basket.
2. Estimate: tier, cost, ready-by time, temporary copy days, free-download allowance used.
3. Submit `RestoreObject` requests and write the basket file `_restores/<basket-id>.json` (the list of keys).
4. One email when the whole basket is ready. S3 emits one `s3:ObjectRestore:Completed` event per object, so the setup stack includes a small Lambda function that receives the events, checks them against the basket file, and publishes a single readable summary to SNS when the last object is ready. It must be idempotent and cheap: it leaves a "ready" marker per file under `_restores/<basket-id>/ready/` (the app writes the markers of files already restored when asked, which emit no event) and never reads `data/`, so it costs a few S3 requests per file (about 1.5 US cents per 1,000 files). Fallback if this proves fiddly: a one-off EventBridge Scheduler message at the expected ready time. The app also polls status while it is open.
5. Download, verify SHA-256, place files in the chosen folder.
6. The temporary copy expires automatically after the chosen number of days. The archived object stays in Deep Archive.

### 5.4 Apple Photos import (Mac)
1. Choose albums, date ranges or "older than N years".
2. osxphotos exports originals plus edited versions (optional) with metadata into a staging folder, downloading missing originals from iCloud. Export in chunks of a few GB so the staging folder never fills the disk.
3. Run the normal archive flow on the staging folder.
4. Add the archived items to the Photos album "IceDepot: archived". The user deletes them in Photos manually, because deleting there also removes them from iCloud on every device.
5. Remove the exported copies that are verified in the archive from the staging chunk folder (both files of a Live Photo), unless `--keep-staging` is given. These are IceDepot's own temporary copies: the originals in Photos are never deleted, moved or changed. This is one of the two exceptions to safety rule 2 (decision of December 18, 2026).

### 5.5 Cloud-synced folders (iCloud Drive, Google Drive for desktop)
Most of the files to archive live in folders synced by iCloud Drive or Google Drive, which behave differently from plain folders:
- **Cloud-only files.** With "Optimize Mac Storage" or Drive streaming, many files are placeholders. Reading them to hash and upload downloads them first. The scan detects them (the dataless flag on macOS), shows how much will be downloaded, and checks free disk space before starting. Chunked mode (v0.5) processes a few GB at a time and pauses while the user frees space, so the disk never fills.
- **Google pointer files.** `.gdoc`, `.gsheet`, `.gslides` and similar files are links to online documents, not the documents. They are skipped and listed in the report. Google documents must be exported first (Download in the Google editor, or Google Takeout) before they can be archived.
- **Deleting is not free space yet.** When the user deletes archived files from iCloud Drive they go to Recently Deleted, and from Google Drive to the Drive bin. Both keep counting against the quota for about 30 days unless emptied. The report says so.
- **Never scan library bundles.** `.photoslibrary` and similar packages are skipped. Photos go through the Apple Photos import (5.4).

---

## 6. Architecture

```
            Browser tab (http://icedepot.localhost:4233)
            Jinja2 pages + HTMX + small scripts of its own (no Node build)
                              │  cookie session, CSRF, Host/Origin checks
┌─────────────────────────────▼───────────────────────────────────────┐
│ icedepot (one Python process, started by `uvx icedepot`)            │
│                                                                     │
│  web/        FastAPI routes, templates, static assets               │
│  cli/        Typer: serve, archive, restore, status, setup, rebuild │
│  core/                                                              │
│   auth       credential chain (aws login), role switching           │
│   storage    boto3 S3: upload (s3transfer), restore, head, list     │
│   catalog    SQLite + FTS5, snapshots, rebuild from bucket          │
│   media      Pillow, MP4/HEIC box reader, Quick Look or user ffmpeg │
│   scanner    walk, ignore rules, hashing, dedupe                    │
│   jobs       persistent queue in SQLite, worker threads, resume     │
│   cost       estimator (storage, requests, restore, egress)         │
│  integrations/apple_photos (osxphotos, macOS extra)                 │
└───────────────┬─────────────────────────────────────┬───────────────┘
                │ boto3                               │ local files
        ┌───────▼────────────────────┐        ┌───────▼────────────────┐
        │ S3 bucket                  │        │ App data folder        │
        │ data/      DEEP_ARCHIVE    │        │ catalog.sqlite         │
        │ _thumbs/   STANDARD        │        │ thumbs cache, logs     │
        │ _manifests/ STANDARD       │        │ config.toml            │
        │ _catalog/  STANDARD        │        └────────────────────────┘
        │ README.txt STANDARD        │
        └───────┬────────────────────┘
                │ restore completed event
        ┌───────▼────────┐
        │ SNS topic       │──► email to the owner
        └────────────────┘
```

**Tech choices**
| Area | Choice | Why |
|---|---|---|
| Runtime and packaging | Python 3.11.5+, uv, PyPI | One package for every OS; `uvx icedepot` needs no install step. |
| AWS | boto3 with the CRT extra (`boto3[crt]`) / s3transfer | Most complete AWS SDK; multipart, checksums, restore. The CRT extra is required to read `aws login` sessions (awscrt 0.30.0 or newer) and for CRC64NVME checksums. |
| Web | FastAPI + Uvicorn, Jinja2, HTMX | No JavaScript build chain; easy for contributors. HTMX only for live progress and dialogs: every page works without JavaScript. |
| Look | One hand-written style sheet; vendored Instrument Sans, JetBrains Mono (OFL) and Lucide icons (ISC) | Decided 2026-12-22: the glacier palette, with coral only for ready, green only for verified or safe, red only for deleting and problems. |
| Viewer | A small script of IceDepot's own | Works offline; no CDN calls; no dependency. |
| Catalog | SQLite with FTS5 (standard library) | Fast local search, single file, easy to back up. |
| Images | Pillow; rawpy (optional extra) | HEIC thumbnails through macOS Quick Look only; none on Windows and Linux for now. No GPL code in the default install (`pillow-heif` ships x265, GPL). |
| PDFs | pypdfium2 (PDFium) | First page only, drawn in a separate `python -I` process with a time limit. Apache-2.0 or BSD-3-Clause, no GPL code. |
| Video | macOS Quick Look; elsewhere an ffmpeg the user installed, or the opt-in `video` extra (imageio-ffmpeg) | Posters, including iPhone HEVC. Duration, dimensions, capture date and GPS are read from the MP4/MOV boxes in pure Python, with no outside program. ffmpeg is never bundled (common builds are GPL); a bundled installer must not include the `video` extra. |
| Apple Photos | osxphotos (optional extra `icedepot[apple-photos]`, macOS only) | Keeps metadata that Photos' own export drops; can download missing originals from iCloud. |
| Paths | platformdirs | `~/Library/Application Support/IceDepot` on Mac, `%LOCALAPPDATA%\IceDepot` on Windows. |
| CLI | Typer | Every web action also available from the terminal; easier testing. |

**Process model.** One local process: the web server plus a worker pool (threads for S3 transfers, subprocesses for ffmpeg). Jobs live in SQLite, so an interrupted upload resumes on next start. The core has no web dependency, so a future desktop shell (for example Tauri with this package as a sidecar) can reuse it unchanged.

---

## 7. Bucket layout (open spec)

Default bucket name: `icedepot-<account-id>-<region>`. One bucket per owner; several folders inside.

```
s3://icedepot-123456789012-us-east-1/
├── README.txt                              STANDARD   how to recover files without IceDepot
├── icedepot.json                           STANDARD   marks the bucket: layout version, catalog generation, write lock
├── data/                                   DEEP_ARCHIVE
│   └── <folder of the archive>/<path in the chosen folder>
│       e.g. data/photo/2019/Koh Samui/IMG_4821.HEIC
│   └── <collection>/_packs/                reserved for small-file packs (after 1.0)
├── _thumbs/                                STANDARD
│   └── <sha256[0:2]>/<sha256>/
│       ├── s256.webp                       grid thumbnail (~20 KB)
│       ├── p512.webp                       photo preview (~30 KB, optional, the default)
│       ├── p1024.webp                      photo preview (~90 KB, optional, when chosen)
│       ├── p1600.webp                      photo preview of earlier versions (~200 KB, no longer made)
│       ├── poster.webp                     video poster (~30 KB)
│       ├── clip480-5s.mp4                  5-second video preview (~1 MB, optional, the default)
│       └── clip480.mp4                     10-second video preview (~2 MB, optional, when chosen)
├── _manifests/                             STANDARD
│   └── <batch-id>.jsonl.gz                 one line per file: key, size, sha256, mtime, media metadata
├── _catalog/                               STANDARD
│   └── catalog-<UTC timestamp>-<6 hex>.sqlite.gz   last 10 snapshots kept
├── _restores/                              STANDARD
│   └── <basket-id>.json                    keys of a restore basket, read by the email function
├── _deletions/                             STANDARD
│   └── <UTC timestamp>-<6 hex>.json        keys, sizes and SHA-256 of files deleted from the archive
└── _moves/                                 STANDARD
    └── <UTC timestamp>-<6 hex>.jsonl.gz    keys of files moved in IceDepot, and the folder each is shown in; folders made or removed
```

**Conventions**
- **Keys keep the original path** so files stay recognizable in any S3 tool. Keys are normalized to Unicode NFC (macOS file names can be NFD). Characters invalid on Windows are kept in the key and only replaced when restoring to Windows. Max key length 1,024 bytes.
- **Thumbnails are content-addressed** by SHA-256, so identical files share one thumbnail and renames do not break previews.
- **Object metadata** (S3 user metadata, 2 KB limit, ASCII only): `icedepot-sha256`, `icedepot-mtime`, `icedepot-batch`, `icedepot-captured`, `icedepot-schema` (layout version).
- **Integrity.** Every upload carries a full-object CRC64NVME checksum, which S3 verifies on arrival and returns from HeadObject, for single and multipart uploads alike. SHA-256 is the file's identity (duplicates, thumbnails, restore verification) and lives in `icedepot-sha256` and the manifest. S3's own SHA-256 checksum is not used: for a multipart upload it is a checksum of the part checksums, not of the file.
- **Never overwrite.** A key that already exists is never written again. Same content: skip. Different content: add a ` (2)` suffix before the extension. The app writes with `If-None-Match: *`, and the bucket policy makes S3 refuse any write under `data/` and `_manifests/` without it (9).
- **The folder of the archive** is a path of one or more names that the user gives when a batch starts, with the name of the selected folder at its end unless they say not to (default: that name alone). The records call its first name the `collection`, and keep the rest in `rel_path`, so keys and records are the same as before folder paths (2026-12-25): `data/<collection>/<rel_path>`.
- **Multipart:** 64 MB parts (fewer requests, room for very large videos).
- **Storage classes:** originals in `DEEP_ARCHIVE`, everything else in `STANDARD`. Standard-IA is avoided for thumbnails because of its 128 KB minimum billable object size.
- **Packs (after 1.0):** `_packs/` is reserved for bundling very small files into standard ZIP files. Not built in 1.0: every file is its own object.
- **Manifests make the catalog rebuildable:** list the bucket, read the manifests, match thumbnails by hash. Objects missing from every manifest (a crash between upload and manifest) are recovered from their object metadata.
- **Deletion records.** Manifests are never replaced, so they still list a file deleted from the archive. Before deleting a group of files, the app writes `_deletions/<UTC timestamp>-<6 hex>.json` (with `If-None-Match: *`, by the everyday role): the keys, sizes and SHA-256 of the files. A rebuild or merge leaves out a key that a record names and `data/` no longer holds, instead of marking it missing. When the key was used again since, it leaves out what older manifests say of it. Removing one other path of a file (`icedepot remove-path`) writes the same kind of record, with no deleted file and the path under `paths`: a rebuild or merge leaves the path out unless a later archive run recorded it again. Deleting a folder writes the same for the files that stay in the archive because they are in another folder too, and a move record when the place shown changes.
- **Move records.** Moving files in IceDepot only changes the place where they are shown; their keys never change. Each move writes `_moves/<UTC timestamp>-<6 hex>.jsonl.gz` (with `If-None-Match: *`, never replaced): one line per file with its key, collection and path. A rebuild or merge applies them in the order S3 received them, and the last one wins. The catalog keeps the names of the records it followed; a sync that finds another one in the bucket follows them all again. A file archived again under its key later is shown where it was archived. A folder the user makes, or removes while it is empty, is a line in the same records (then of version 2, which an IceDepot from before empty folders does not follow); every other folder is only shown because files are in it.
- **README.txt** explains in plain language: what the bucket is, how to restore a file in the AWS console (Restore, Bulk, wait up to 48 hours, then download), and where the manifests are.

---

## 8. Catalog (SQLite)

| Table | Key columns |
|---|---|
| `objects` | id, key, collection, rel_path, size, sha256, mtime, storage_class, s3_checksum, version_id, mime, batch_id, source_path, uploaded_at, status (uploading, verified, missing), shown_collection and shown_path (where a moved file is shown; empty for the others) |
| `folders` | bucket, collection, path (folders the user made, shown with no file in them too; an empty path is a folder at the top) |
| `aliases` | object_id, collection, rel_path, batch_id (other paths where the same content was found) |
| `media` | object_id, kind (photo, video, other), captured_at, width, height, duration_s, camera, lens, lat, lon, place |
| `thumbs` | object_id, variant (s256, poster, p512, p1024, p1600, clip480-5s, clip480), key, bytes |
| `batches` | id, source, started_at, finished_at, files, bytes, report |
| `jobs` | id, type (hash, thumb, upload, verify, restore, download), state, payload JSON, attempts, last_error |
| `restores` / `restore_items` | Not in the catalog: kept in `restores.sqlite`, a separate local file (see below) |
| `tags`, `notes`, `saved_searches` | user organization |
| `search` (FTS5) | file name, path (where it is shown and where it was archived from), tags, notes, place, caption |
| `settings`, `profiles` | bucket, region, preview options, ignore rules, bandwidth |

Snapshots: gzip of the SQLite file to `_catalog/` after each session and before risky operations. Rebuild command: `icedepot rebuild-catalog`.

Restore baskets live in their own local file, `restores.sqlite`, next to the catalog: tables `baskets` (id, bucket, created_at, requested_at, tier, days, ready_by, checked_at) and `items` (basket id, key, collection, rel_path, size, sha256, state: basket, requested, ready, expired or failed, requested_at, ready_at, expires_at, error). Catalog sync (8.1) compares and may replace the catalog, so a basket kept there would make it look changed or be lost. One open basket per bucket; a basket holds at most 1,000 files, so the restore email function stays within its time limit (17, question 12). Each request writes `_restores/<basket-id>.json` before the `RestoreObject` calls; the basket file is never replaced. Two more tables record downloads: `downloads` (basket id, key, local path, state: downloading, verified, damaged or failed, started_at, finished_at, error, earlier damaged copies) and `fetched` (month, bytes downloaded from S3 on this computer), which free-download mode reads.

The folders under review on the archive page live in `reviews.sqlite`, for the same reason and because they hold local paths: tables `reviews` (id, folder, names, collection, previews, stopped) and `hashed` (review id, rel_path, size, mtime_ns, sha256, ctime_ns). It is a memory of what was read, so a restart does not read it again; the person's answer to a review is not kept. Up to 4 folders are read side by side (they share 8 downloads at a time and the free disk space); uploads, catalog syncs and audits take turns, so there is one writer.

### 8.1 Several computers
The archive is used from more than one computer (for example a desktop and a laptop), each with its own local catalog.
- `icedepot.json` at the bucket root holds the generation number and device name of the latest snapshot.
- On start, the app compares its local generation with the bucket. Bucket newer: download the snapshot. Local newer (a session that ended before its snapshot): upload it.
- Both changed: never pick one silently. Rebuild the file list from the manifests, merge tags, notes and favorites by most recent change, and tell the user.
- One writer at a time: a job that changes the archive first writes a short-lived lock in `icedepot.json` (device, time), using S3 conditional writes. Another computer that sees the lock opens read-only until it clears or expires. The lock lasts 15 minutes and is renewed every 5 minutes while the job runs. `icedepot unlock`, or the unlock page that the sign in the menu leads to, removes a lock left by a job that stopped, after asking. Only the lock that was shown is removed: one that was renewed since stays.
- Moving files needs no lock: each move only adds a record with a name of its own (7), which the other computer reads when it merges. A sync that finds the local records changed since it started leaves them and asks to sync again.

---

## 9. AWS setup

Delivered as one CloudFormation template inside the package (`src/icedepot/aws/icedepot-setup.yaml`), so the installed app can offer it. The person deploys it in the AWS console (see 9.1). The app never deploys it: the stack sets the everyday user's console password, and the app must never ask for or handle an AWS secret (safety rule 4), so the person types it only on AWS's own CloudFormation page.

| Resource | Settings |
|---|---|
| S3 bucket | Block Public Access (all four), default encryption SSE-S3, bucket owner enforced, versioning on |
| Lifecycle rules | Abort incomplete multipart uploads after 7 days; expire noncurrent versions after 180 days under `data/` and after 30 days elsewhere; remove expired delete markers |
| Bucket policy | One Deny for every principal: `s3:PutObject` on `data/*` and `_manifests/*` when `s3:ObjectCreationOperation` is true and the request has no `If-None-Match` (`Null` on `s3:if-none-match`). S3 then refuses to replace an archived original or run manifest, for both roles, other identities and root; multipart parts still go up and the completion is checked; `CopyObject` into these prefixes is refused. It grants nothing, so Block Public Access stays fully on. Only root (or an account administrator) can change it. |
| Restore notification | `s3:ObjectRestore:Completed` on `data/` to a small Lambda function (Python, inline in the template) that marks each restored file ready in its baskets and publishes one summary per basket to an SNS topic when every file of the basket is marked. Email subscription to the owner, who must click the confirmation link AWS sends. |
| IAM user for everyday sign-in | Name from the `UserName` parameter (default `icedepot`). Console password typed by the person into the `ConsolePassword` parameter (NoEcho, at least 14 characters, no default), with `PasswordResetRequired: true`, so AWS asks for a new password at the first sign-in. May only sign in from the browser (AWS's managed `SignInLocalDevelopmentAccess` policy, used by `aws login`), change its own password, list its MFA devices, change its own MFA devices (any device name) only in a session signed in with MFA in the last 15 minutes (`aws:MultiFactorAuthPresent` `true` and `aws:MultiFactorAuthAge` below 900, also as two explicit Deny statements), assume the two roles below, see the names, sizes and dates of the files in the bucket in the S3 console (`s3:ListBucket`, and the names of the account's buckets; it can open none), and choose how old its MFA sign-in may be for `IceDepotAdmin` (its own tag `icedepot-delete-sign-in`, known values only, also only with MFA from the last 15 minutes). Root assigns the first MFA device during setup. No access keys. |
| IAM role `IceDepotUser` | List, Get, Head, Put, RestoreObject on the bucket; no `DeleteObject` on `data/`, and no replacing under `data/` (bucket policy). Reads the bucket policy for the health check. Lists the account's bucket names (`s3:ListAllMyBuckets`, the one S3 permission that cannot be limited to the bucket) so the S3 console's bucket list works. Every S3 permission of both roles holds only for a bucket in the same account (`aws:ResourceAccount`), and every S3 call from the app names the expected owner (`ExpectedBucketOwner`), so a bucket of the same name in another account is never used. Assumable by the everyday IAM user, and by other identities in the same account (other sign-ins, such as Identity Center, still work but are not supported or documented). |
| IAM role `IceDepotAdmin` | User rights plus delete and bucket configuration. Assumable only by a session signed in with MFA (`aws:MultiFactorAuthPresent` is `true`) in the last 24 hours (`aws:MultiFactorAuthAge` below 86,400), or for the everyday user in the last 3, 7, 14 or 30 days or at any time, when its tag `icedepot-delete-sign-in` says so: in practice the everyday IAM user, or another IAM user of the account, signed in through `aws login` with MFA. Sessions without MFA, for example from an access key or Identity Center, cannot assume it; see 10.1. |
| Sign-in duration | A custom resource (`Custom::IceDepotSignInDuration`) backed by a small inline Lambda function calls `iam:UpdateLoginProfile` on the everyday user with `MaxSigninSessionDuration` = `SignInDays` x 86,400 seconds (default 90 days), on create and when `SignInDays` or the user name changes; removing it clears the value. The function's role may only call `iam:UpdateLoginProfile` on that user. It never blocks the setup: on failure the `SignInDuration` output says "Not set" with the error code. With `SignInDays` 0 none of this is created. See 10.1. |
| AWS Budget | Monthly cost budget with an email alert (default $5, parameter) |
| Parameters | Owner email, budget amount, user name (default `icedepot`), console password (typed, hidden), sign-in days (`SignInDays`, 0 to 90, default 90; 0 leaves AWS's default of 12 hours). The region is not a parameter: the stack is created in the region chosen in the console (us-east-1 has the cheapest Deep Archive price), and the bucket name `icedepot-<account>-<region>` follows it |

Notes for the template:
- Deploying the stack needs administrator rights once. For a new account that is the root user: the person signs in as root, approves the stack, signs out, and from then on signs in only as the everyday IAM user. Nobody creates an IAM user by hand.
- The stack creates an IAM user with a custom name, so it needs `CAPABILITY_NAMED_IAM`: the person ticks AWS's "I acknowledge that AWS CloudFormation might create IAM resources with custom names" box. The setup page says to expect it and explains what is created.
- CloudFormation keeps the typed password with the stack, masked. The forced change at the first sign-in means the password in daily use never went through the setup form. The setup page also asks the person to turn on MFA, which the `IceDepotAdmin` role needs: root assigns the first device to the IceDepot user before signing out, because the IceDepot user can change its MFA devices only within 15 minutes of a sign-in with MFA. Otherwise a copied 90-day sign-in could enrol its own device and reach `IceDepotAdmin`.
- IceDepot never sees the password and stores no keys.
- The bucket name follows a fixed rule, so the notification, the function and the topic policy can refer to it without a circular dependency.
- Permissions to include: S3 may invoke the function; the function may list, read and write `_restores/` and publish to the topic; it has no access to `data/`.

Object Lock (governance mode) is not enabled by default: see open questions.

### 9.1 Getting the template

- **From the setup page (the supported path):** the local IceDepot page has a "Download the setup template" button, served by the local server from the bundled file. The setup page then walks the person through CloudFormation → Create stack → "Upload a template file", with the exact button names.
- **Later, only if decided (backlog):** a "Launch stack" link that opens the CloudFormation console with the template and the stack name filled in. CloudFormation reads a template URL only from S3, not from GitHub, so this needs a public copy in a separate templates bucket (see `docs/going-public.md`), and the README and the setup page would show the link. It is optional and not needed to make the repository public. Until it is decided, the download from the setup page and `icedepot setup aws` stay the supported paths, private or public.
- **From the command line:** `icedepot setup aws` saves the bundled template as `icedepot-setup.yaml` (never overwriting a file) and prints the same console steps. It makes no AWS call and never asks for a password (safety rule 4). `--region` saves the archive's region for later runs. `icedepot status` then shows who is signed in and the bucket health.

---

## 10. Sign-in and security

### 10.1 Sign-in modes
| Mode | Release | How it works |
|---|---|---|
| Sign in with `aws login` as the everyday IAM user | v0.1 (the one supported mode) | The person installs the AWS CLI (2.32 or newer), chooses the region of the setup stack in IceDepot and presses **Sign in to AWS**. IceDepot runs `aws login` in the background, and the person signs in on AWS's own page in the browser as the IAM user the setup stack created (9). Running `aws login` in a terminal does the same. **Sign out** runs `aws logout` for the same profile. boto3 reads that session (OAuth 2.0 with PKCE, DPoP-signed refresh, CRT extra, awscrt 0.30.0 or newer; checked 2026-12-10). It renews itself every 15 minutes, for up to 12 hours by default. No access key exists. The app calls `sts:GetCallerIdentity` and shows who is signed in, or step-by-step instructions. |
| Other sessions from the boto3 chain | Works, not supported | Identity Center (`aws sso login`), environment variables and profiles still work, because the app reads the boto3 default chain, but the docs and the setup cover only `aws login`. Sessions without MFA never reach `IceDepotAdmin`. |
| 90-day sign-in | Should; M1 (change `m1-90-day-sign-in`) | Decided 2026-12-17. Since 2026-12-14 each IAM user's `aws login` sessions can last 1 hour to 90 days (the user's **Sign-in duration**, `MaxSigninSessionDuration` on its login profile; console sessions are not affected). Set the everyday user to 90 days, in the setup stack if CloudFormation supports it, otherwise as a console step done as root during setup. **Built 2026-12-17:** CloudFormation has no property for it (`AWS::IAM::User` `LoginProfile` has only `Password` and `PasswordResetRequired`), so the setup steps had a console step done as root right after the stack is created (IAM, Users, the user, Edit, Sign-in duration, Save changes). **Changed 2026-12-17 (change `m1-sign-in-duration-in-stack`):** `iam:UpdateLoginProfile` sets `MaxSigninSessionDuration` without root, once per user, so the setup stack sets it with a small custom resource (`SignInDays` parameter, default 90, 0 to turn it off; see 9) and the root console step is gone. The console steps stay in `docs/aws-access.md` as the fallback. The app reads the value (`iam:GetLoginProfile` on itself, with the sign-in session) and shows it on the health page and in `icedepot status`, with how to make it longer when it is under 7 days. Add `aws:MultiFactorAuthAge` (built: less than 12 hours; since 2026-12-26 24 hours or what the user chose, see section 27) to the `IceDepotAdmin` trust policy, so a 90-day session does everyday work but admin still needs a recent MFA sign-in. Risk: the session is a plain file in the home folder (`~/.aws/login/cache/`); a copy on another machine may give the same access as a leaked access key, below (including the names of every bucket in the account), for up to 90 days. A new sign-in duration applies only to sign-ins made after the change, so the person runs `aws login` once more. Real-account tests: whether `aws login` sessions carry the MFA age, and whether a copied session file works elsewhere. |
| Optional access-key sign-in | Could; backlog, decide later | For people who prefer not to sign in again. The person creates an access key for the everyday IAM user in the console and stores it with the AWS CLI (`aws configure`); IceDepot reads it through the boto3 chain and never asks for, shows or stores it (safety rule 4). No MFA, so it reaches `IceDepotUser` only, never admin. A leaked key still allows, through `IceDepotUser`: the names of every bucket in the account, reading every thumbnail and preview, starting paid restores, replacing IceDepot's other files and deleting IceDepot's records under `_catalog/` and `_restores/`. The key works until it is deleted: rotate it (for example every 90 days) and delete it when unused. Never root keys: they cannot be limited and open the whole account. Building it needs a later change (today the stack creates no key and the user cannot manage its own keys). |

**Admin needs MFA.** `IceDepotAdmin` needs a session signed in with MFA, so only `aws login` with an MFA-enabled IAM user reaches it. Sessions without MFA, for example from an access key or Identity Center, get `IceDepotUser` only. When the admin screens come, a refused switch must tell the person to turn on MFA and run `aws login` again.

**Least privilege in practice.** The everyday IAM user can do nothing on its own except assume the IceDepot roles, see the names in the bucket, and look after its own sign-in. Other sessions (`aws login` as another IAM user, or an unsupported session from the boto3 chain) may carry that identity's full rights, often an administrator. In every case the app assumes the `IceDepotUser` role and works with that, and assumes `IceDepotAdmin` only for the delete and setup screens. If the signed-in identity is the account root user, which cannot assume a role, the app does not use the archive at all: it shows a banner asking the person to sign in as the everyday IAM user from the setup stack. If another identity cannot assume `IceDepotUser`, the app says the setup is missing and links to the setup page. The app works with the session's own rights for one thing only, the sign-in itself: to read how long it lasts and whether MFA is on, and to read and change how long it can delete (27).

### 10.2 Local web server hardening
- Listen on loopback only (127.0.0.1 and ::1), port 4233, or a random free one when it is taken.
- A phone never reaches this server. While the user turns on the access over Wi-Fi, a second server with a small app of its own listens on one private address: add and view photos only, behind a password, off at each start (`openspec/specs/phone-access`). It is plain HTTP, and the app says so.
- A random token generated at each launch is passed once in the opening URL, then kept in an HttpOnly, SameSite=Strict cookie. Requests without it are rejected.
- Check the Host header (127.0.0.1, localhost or icedepot.localhost with the right port) to block DNS-rebinding attacks; check Origin on every state-changing request; CSRF tokens on forms; no CORS.
- AWS credentials live only in the server process, never in the browser or local storage. IceDepot keeps no refresh tokens: the AWS CLI keeps the `aws login` session.
- Strict Content Security Policy; all assets vendored; no calls to third-party servers.
- Least privilege: the everyday role cannot delete archived originals. Delete features appear only with the admin role.
- No telemetry.

---

## 11. Cost model

**Rates used (us-east-1, checked Dec 2026; re-check before release):**
| Item | Rate |
|---|---|
| Deep Archive storage | $0.00099 per GB per month (about $1 per TB) |
| Per archived object overhead | 40 KB: 8 KB at S3 Standard rate, 32 KB at Deep Archive rate |
| Upload requests (PUT to Deep Archive) | about $0.05 per 1,000 |
| Restore, Bulk (within 48 h) | $0.0025 per GB, plus about $0.025 per 1,000 requests |
| Restore, Standard (within 12 h) | $0.02 per GB, plus about $0.10 per 1,000 requests |
| Temporary restored copy | S3 Standard rate ($0.023 per GB per month) for the days chosen |
| Download to the internet | first 100 GB per month free (account-wide), then about $0.09 per GB |
| Minimum storage duration | 180 days (deleting earlier is charged for the remaining days) |
| Thumbnails and previews | S3 Standard, $0.023 per GB per month |

**Simulation: 100 GB first month, then +10 GB per month, average file 5 MB**
| Month | Stored | Files | Monthly bill | Running total |
|---|---|---|---|---|
| 1 | 100 GB | 20,480 | $1.13 (of which $1.02 upload requests) | $1.13 |
| 6 | 150 GB | 30,720 | $0.26 | $2.31 |
| 12 | 210 GB | 43,008 | $0.32 | $4.07 |
| 24 | 330 GB | 67,584 | $0.44 | $8.70 |
| 60 | 690 GB | 141,312 | $0.81 | $31.53 |

**Restore examples:** one 5 GB folder Bulk $0.06, Standard $0.23; 50 GB Standard $2.29; everything at year 5 (690 GB) Bulk about $62, of which $53 is download fees beyond the free 100 GB.

**Previews example:** 20,000 photos (256 px plus the default 512 px preview) and 1,000 videos (poster plus the default 5-second clip, about 1 MB) take about 2 GB in S3 Standard, about $0.05 per month ($0.54 per year). With 1024 px previews and 10-second clips, about 4 GB, $0.09 per month. The 1600 px previews and 10-second clips made before 2026-12-19 took about 6.2 GB, $0.14 per month. Thumbnails alone cost under $0.01 per month.

**Estimator formulas (core/cost.py)**
- Storage per month = GB x 0.00099 + objects x (8 KB x 0.023 + 32 KB x 0.00099) / 1 GB + previews GB x 0.023
- Upload one-time = objects x 0.05 / 1,000 (plus multipart part requests)
- Restore = GB x tier rate + objects x tier request rate + GB x 0.023 x days / 30 + max(0, GB - free allowance left this month) x 0.09

**Guardrails:** an estimate before every upload and restore; a warning when deleting anything younger than 180 days; Bulk as the default tier; free-download mode for large restores; AWS Budget alert from the setup stack.

---

## 12. Packaging and distribution

- **Install and run:** `uvx icedepot` (uv installs Python by itself) or `uv tool install icedepot`. Mac users who want Apple Photos import: `uvx --from "icedepot[apple-photos]" icedepot`.
- **Release:** pushing a tag `vX.Y.Z` runs `release.yml`: build with `uv build`, publish to PyPI with trusted publishing (no stored tokens) from a GitHub environment named `pypi`, then create a GitHub release with notes. Nothing to code-sign.
- **First launch:** opens the browser at the local address with the launch token; the setup page checks the stack, MFA and the sign-in, and the health page the bucket.
- **Background mode:** foreground only until v0.5, which adds LaunchAgent (Mac) and scheduled task (Windows) installers.
- **Updates:** `uvx icedepot@latest` runs the newest release.
- **PyPI name:** no empty placeholder (PyPI's name policy treats empty packages as name squatting, and a pending trusted publisher does not reserve the name). Configure the pending publisher at the start of M0, and publish `0.1.0a1` at the end of M0, when `uvx icedepot` serves a real page. Publishing to PyPI makes the source public (the sdist contains it), even while the repository is private.
- **Platform notes:**
  - macOS: Python runs from Terminal, so folder and Photos permission prompts are granted to the Terminal app; the docs explain this. Photos import needs Photos automation permission.
  - Windows: long paths, file locking during reads, NFC normalization, invalid characters handled at restore time.
- **Later bridge (not planned now):** wrap the same package as a Tauri sidecar to offer signed installers for non-technical users.

---

## 13. Testing and quality

- pytest unit tests for the core (scanner, hashing, cost estimator, key naming and collisions, duplicates and aliases, catalog, cloud-only and pointer-file detection).
- AWS behaviour mocked with moto (check its restore emulation for Deep Archive) and tested end to end against a real test bucket with tiny files once per release.
- Media fixtures: JPEG, PNG, HEIC, HEIC with GPS, iPhone HEVC MOV, H.264 MP4, a RAW file, odd file names (NFD, emoji, Windows-invalid characters, very long paths).
- CI matrix: macOS (Apple Silicon), Windows, Linux; Python 3.11 to 3.13. The repository is public, so Actions minutes are free and every pull request, push to `main` and manual run checks all three systems with Python 3.11 to 3.13; a push to `main` skips the tests when the merged pull request passed them with the very same files (while it was private, only Linux ran on pull requests, to save minutes). CI does not run on other branches or on tags. macOS runs in its own workflow, because GitHub often gives macOS jobs no runner (since November 2026); the macOS workflow is then re-run on its own, does not turn the main CI red and does not hold up a merge; its result is followed up afterwards.
- Safety tests: no code path deletes, moves or trashes a local file (a test fails if the code calls a file-delete or trash function; the named exceptions are IceDepot's own settings file, LaunchAgent file, verified Photos staging copies and its own saved copies of previews); a crash mid-batch leaves files untouched and resumes cleanly; a file changed after hashing is not listed as safe to delete; every delete from the archive asks for confirmation first.
- Automated tests never touch real user folders or a real AWS account: temporary folders and moto only. Real-bucket tests run only when `ICEDEPOT_TEST_BUCKET` is set.
- Static checks: ruff, mypy (core), dependency audit.

---

## 14. Roadmap

Effort is a rough estimate for part-time weekends with Claude Code.

| Milestone | Scope | Exit criteria | Effort |
|---|---|---|---|
| **M0 Foundations** | Open-source files and GitHub settings (S8), engineering setup, OpenSpec, CLAUDE.md and CI (S9), uv packaging, `uvx icedepot` serving a page, CloudFormation setup, session sign-in, bucket health check, first alpha on PyPI (S10) | CI green on Linux, macOS and Windows (macOS: the latest commit on `main` has a passing macOS run, re-runs allowed); `uv run poe check` and `openspec validate --all --strict` pass locally; every M0 change is archived into `openspec/specs/`; the repository could go public as is; a fresh Mac goes from a fresh AWS account to a healthy bucket in under 15 minutes: root used once, no access key, no IAM user made by hand, no terminal step besides starting IceDepot | 1 weekend |
| **M1 Archive (v0.1)** | Scan (with cloud-only and pointer-file detection), hash, deduplicate with aliases, dry run, thumbnails (photos, HEIC, video posters), upload, verify, manifests, catalog, "safe to delete" report and "where did my files go" note (no local deletes), bucket README and `icedepot.json`, catalog snapshots, keep-awake, 90-day sign-in with an MFA-age limit on `IceDepotAdmin` (10.1) | 10 GB of real photos and videos archived, verified, local space freed, catalog rebuildable | 1-1.5 weekends |
| **M2 Browse and search (v0.2)** | Folder view, gallery, lightbox, timeline, FTS search, filters, photo previews, video clips, catalog sync between computers (8.1) | Find any file in under a second; play video previews without restore; a second computer shows what the first one archived | 0.5-1 weekend |
| **M3 Restore (v0.3)** | Basket, estimator, restore requests, one summary email per basket, status, download and verify, free-download mode, share links | One real Bulk restore of 20 or more files completed and verified end to end, with a single email | 1 weekend |
| **M4 UX/UI review (v0.4)** | A review pass over the user experience and interface of the main screens: archive, browse, search and restore. Done after M3 | Each main screen reviewed with the maintainer, and the agreed fixes merged | 0.5 weekend |
| **M5 Mac power features (v0.5)** | Apple Photos import (Live Photos kept together), chunked mode for cloud-synced folders, background service, pause, resume and bandwidth limit | Several years of iPhone photos archived from an Apple Photos library with metadata intact | 1.5-2 weekends |
| **M6 Windows parity and 1.0** | Windows path handling, delete from the archive, integrity audit report, launch | Same test plan passes on Windows; public launch | 1-1.5 weekends |
| **Backlog** | No feature is waiting (2026-12-25). Two ideas are still to decide: the access key (10.1) and a "Launch stack" link (9.1) | New items go here | Open |
| **Dropped until there is a real need** | RAW thumbnails; tags, notes, favorites and saved searches; iCloud for Windows source; optional storage class choice: S3 Glacier Instant Retrieval for rarely opened files that must come back at once, beside the default Deep Archive | Kept here so they are not forgotten. Not part of "the remaining backlog": each comes back only when the maintainer asks for it by name (26) | None |
| **After 1.0** | AI search, map and places, duplicate finder, restore drill scheduler, cost dashboard, second copy via rclone, watch folder, small-file packs, optional encryption, EN/FR | Driven by user feedback | Open |

Total to 1.0: about 7-9 weekends.

**Launch plan:** GitHub repo public from M0 (build in public), short LinkedIn posts at each milestone, launch at 1.0 on Show HN and in the r/DataHoarder, r/selfhosted, r/aws and r/macapps communities. Watch stars, issues and "would pay for a Mac app" requests to decide on a paid convenience app later.

---

## 15. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Losing the only copy after local deletion | Low | Very high | The app never deletes local files; the report lists a file as safe to delete only after checksum verification; second copy recommended (another provider); restore drills; README for recovery |
| Unexpected AWS bill (big restore, early deletion) | Medium | Medium | Estimates before every action, Bulk default, free-download mode, 180-day warnings, AWS Budget alert |
| Uploads stop when the terminal or laptop sleeps | Medium | Low | Resumable job queue, background mode, LaunchAgent / scheduled task |
| macOS permission prompts confuse users (granted to Terminal) | Medium | Low | Clear docs, native folder picker, permission checks with guidance |
| HEIC or HEVC edge cases (Live Photos, odd containers) | Medium | Low | Fixture library, fallback to a generic icon, never block the archive on a thumbnail failure |
| Local web server attacked from another website | Low | High | Section 10.2 hardening; security tests in CI |
| osxphotos changes or breaks with a macOS update | Medium | Medium | Optional extra; pin versions; manual folder export as fallback |
| Catalog corruption or loss | Low | Medium | Snapshots in S3, manifests, rebuild command |
| Two computers change the catalog separately | Medium | Medium | Generation check on start, write lock, rebuild from manifests and merge (8.1) |
| Archiving from iCloud Drive or Google Drive fills the disk, or frees no cloud space | High | Medium | Cloud-only detection, disk space check, chunked mode, reminder to empty Recently Deleted and the Drive bin (5.5) |
| Google documents archived as empty pointer files | Medium | High | Pointer files are skipped and listed; export instructions in the report |
| Scope creep into a backup app | Medium | Medium | Non-goals list; "move, browse, restore" as the product test |
| Single maintainer burnout | Medium | Medium | Simple stack, open spec, good first issues, small releases |

---

## 16. Open-source setup

**Repository:** `icedepot` on GitHub (same name as the PyPI package, the command and the Python import). Created private on 2026-12-10; made public when the maintainer decides, at the latest for the 1.0 launch.

**Files in the repository from the first commit (story S8)**
| File | Content |
|---|---|
| `LICENSE` | Apache License 2.0, full text |
| `NOTICE` | Copyright 2026 Alex Lossing; third-party notices (installed packages, the opt-in `video` extra, vendored web assets) |
| `README.md` | What it is, status (pre-alpha), install, screenshots later, no-telemetry statement, AWS non-affiliation notice, link to the spec |
| `CONTRIBUTING.md` | Setup in one command, checks to run, commit style, how to propose a change to the bucket layout spec |
| `CODE_OF_CONDUCT.md` | Contributor Covenant 2.1 |
| `SECURITY.md` | Report vulnerabilities through GitHub private vulnerability reporting, never in public issues; supported versions |
| `CHANGELOG.md` | Keep a Changelog format, one section per release |
| `.github/ISSUE_TEMPLATE/` | Bug report (OS, version, steps, logs with paths redacted), feature request, config.yml |
| `.github/pull_request_template.md` | What changed, tests, spec updated (yes/no), safety rules respected |
| `.github/dependabot.yml` | Weekly updates for Python dependencies and GitHub Actions |
| `.gitignore` | Python, uv, macOS, Windows, `.env`, local catalogs, test buckets |
| `.pre-commit-config.yaml` | ruff, ruff format, end-of-file and large-file checks, a secret scanner (gitleaks) |

- Every Python file starts with an SPDX line: `# SPDX-License-Identifier: Apache-2.0`.
- No personal data in the repository: test fixtures are generated or come from openly licensed samples, never family photos. Example bucket names and account IDs are fake (`123456789012`).
- Third-party licenses: a CI step lists dependency licenses and fails on anything incompatible with Apache-2.0.

**GitHub settings**
- At creation: private, no README, no .gitignore, no license (the first commit adds them), SHA-1 hash (SHA-256 is still a preview and some tools do not support it).
- General: issues on, wiki off, discussions off until public; squash merge only; delete branches after merge.
- Actions: default workflow permissions read-only; require approval for workflows from outside contributors.
- Security: Dependabot alerts and security updates on. When public, also turn on secret scanning with push protection and private vulnerability reporting (free for public repositories).
- Branch protection on `main` (require the CI checks, no force push, no deletion): on a free GitHub account this is available for public repositories only, so set it on the day the repository goes public.
- Environment `pypi`, used only by `release.yml`, limited to tags `v*`.

**Going public checklist:** secret scan of the full history (gitleaks), README reviewed, branch protection and security settings on, topics added (aws, s3, glacier, archive, photos, python), first release tagged.

**Also**
- CONTRIBUTING.md, code of conduct, issue and PR templates and security policy as listed above.
- The bucket layout and the manifest format published as an open spec: `openspec/specs/bucket-files/` and `openspec/specs/archive-upload/`.
- Labels: good first issue, help wanted, platform:mac, platform:windows.
- Release notes per milestone; semantic versioning.
- No telemetry statement in the README.
- README states that IceDepot is an independent project, not affiliated with or endorsed by Amazon Web Services.

---

## 17. Open questions

None of these block the build: each has a build default to follow until decided otherwise.

1. **Name: decided.** IceDepot (2026-12-10, see decision log). Checked 2026-12-10: icedepot.com (offered for sale through a broker) and icedepot.dev are registered by others; the only US "ICE DEPOT" filing (ice vending, 1991) is abandoned; no live software mark found. Enough for an open-source project on GitHub. Docs can live on GitHub Pages. Before any paid product: a proper trademark search. Keep "Glacier" and "S3" out of the name (AWS marks).
2. **Thumbnail privacy.** Previews of family photos sit in S3 Standard, readable by anyone with bucket access. Bucket is private; encrypt previews too? Build default: no extra encryption (private bucket, SSE-S3).
3. **Versioning on by default?** Safer against overwrites and deletes, small extra cost. Build default: on.
4. **Object Lock (governance mode) as an option** for people who want deletion protection even from their own admin credentials. Build default: off.
5. **Default region:** us-east-1 (cheapest) vs a closer Asian region. Build default: us-east-1, selectable at setup.
6. **Video preview clips on by default?** They are the largest preview cost. Build default: off, switchable per batch.
7. **Client-side encryption:** offer per collection later, accepting that encrypted files are no longer plain? Build default: not in 1.0.
8. **Second backend:** Google Cloud Storage Archive (instant reads, higher retrieval fees) as a later option? Build default: not in 1.0.
9. **Restore email design:** a Lambda function that groups events per basket (exact, one more resource to maintain) or a scheduled message at the expected ready time (simpler, less exact). Build default: Lambda.
10. **Small-file packs:** deferred to after 1.0 in the pre-build review. Say so if they should come back into 1.0.
11. **Browser sign-in run by IceDepot itself:** may a third-party app run the `aws login` browser flow (signin service, OAuth 2.0 with PKCE and DPoP), and which client must it register as? Which permissions does the everyday IAM user need for it? Build default: try it first in batch 2 of M0; if it is not allowed, the setup page asks for the AWS CLI and `aws login` once. **Finding (2026-12-16, from the AWS CLI source and the AWS SDK data, not yet tried on a real account):** `aws login` signs in with AWS-owned client IDs (`arn:aws:signin:::devtools/same-device` and `.../cross-device`), using OAuth 2.0 with PKCE and DPoP. AWS documents no client ID for other apps. The IAM data lists `signin:CreateOAuth2PublicClient` (dynamic client registration), a lead for a later change. The everyday user needs `signin:AuthorizeOAuth2Access` and `signin:CreateOAuth2Token`; the setup stack attaches AWS's managed `SignInLocalDevelopmentAccess` policy, which grants them on `oauth2/public-client/*`, so AWS keeps it right if the flow changes. Decision for now: the setup page asks for the AWS CLI and `aws login`; a built-in "Sign in with AWS" button waits for a later change. **Closed 2026-12-17:** AWS documents no sign-in client for apps other than its own tools, and the `signin:CreateOAuth2PublicClient` lead was not explored; the button is dropped by decision. `aws login` stays the sign-in (10.1). **Reopened 2026-12-22:** the button is back, without a client of its own: it runs `aws login` (10.1, 18).
12. **Restore email for big baskets:** the restore function lists every open basket and checks each file with HeadObject when a restore completes, within a 60-second limit. Sent baskets are skipped before any HeadObject, but a basket of thousands of files, or many open baskets, could still run out of time and send no email. Build default for M1: measure with a large basket in moto, then keep a per-basket count of restored files instead of checking every file, or raise the limit.

---

## 18. Decision log (2026-12-09; name and pre-build review 2026-12-10)

| Decision | Reasoning |
|---|---|
| Deep Archive as a cheap second copy next to an everyday cloud drive | Bigger consumer cloud plans cost far more per terabyte; Deep Archive costs about $1 per TB per month, and two providers are safer than one |
| Build an archive manager on Deep Archive | No existing open-source tool combines plain objects, thumbnail catalog, restore basket and a verified "archive, then safe to delete" flow |
| Not a backup app like Arq | Arq copies what is on the drive; deleted files live only in old backup records; packed and encrypted format; names only, no previews |
| Open source first (Apache-2.0); paid convenience app only if demand appears | Small, crowded paid market ($15-50 S3 apps); open format builds trust for archives |
| Python + uv, Mac first, Windows compatible, no mobile app | Weighted score 4.10 vs Tauri 3.52 vs Electron 3.45 for an open-source v1 for technical users; best libraries for HEIC, Apple Photos and AWS; no signing; easiest maintenance |
| No long-term access keys in the app | Use `aws login`; short-lived credentials only. An optional access key for the everyday IAM user stays in the backlog, to decide later (10.1) |
| Plain objects with original paths, content-addressed thumbnails | Readable without the app; previews survive renames and dedupe |
| Name: IceDepot (renamed from Frostbox on 2026-12-10) | "Frostbox" is crowded: a social-media backup startup, a Windows media player, iOS and Android apps, and two US trademark filings. "IceDepot" is free on PyPI and npm with no GitHub repos (checked 2026-12-09), and no software product uses it. A polar depot is where supplies are left to be collected later, which matches archive then restore |
| Small-file packs deferred to after 1.0 | They save about $5 per 100,000 small files: not worth the complexity and the loss of plain files in v1 |
| Never delete local files; confirm every archive delete (2026-12-16) | The app handles people's only copies, so it leaves every local delete to the user: it only copies to Deep Archive, makes thumbnails and reports which files are verified and safe to delete. Deleting from the archive stays (admin only, with its thumbnails and catalog entry) and always asks for confirmation first. Replaces the earlier "move to the Trash after verification" flow |
| CRC64NVME full-object checksum for upload integrity, SHA-256 as file identity | S3's SHA-256 checksum for a multipart upload is a checksum of part checksums, so it cannot be compared with the file's SHA-256 |
| The app works through the `IceDepotUser` role, not the raw sign-in session | `aws login` sessions carry the console user's full rights |
| The setup stack creates the everyday IAM user; sign-in happens in the browser (2026-12-16) | A person who is not technical gets from a fresh account to a working app with root used once, no access key and no IAM user made by hand. CloudFormation cannot create Identity Center users, and root cannot assume roles. The password is typed by the person and changed at the first sign-in |
| The app never deploys the setup stack; sign-in uses `aws login` for now (2026-12-16) | The stack sets the everyday user's console password, and the app must never ask for or handle an AWS secret (safety rule 4), so the person deploys the stack on AWS's own page and `icedepot setup aws` only saves the template. AWS documents no sign-in client for apps other than its own tools, so a built-in sign-in button waited for a later change (open question 11; dropped 2026-12-17) |
| Archived originals are protected by a bucket policy that requires `If-None-Match` (2026-12-17, replaces the 2026-12-16 decision not to) | The everyday role could still replace an original, and versioning keeps the old version only 180 days. S3 supports enforcing conditional writes in a bucket policy (since 2024-11-25), and `s3:ObjectCreationOperation` exempts the multipart calls that carry no header, which was the reason for the earlier decision. One Deny for every principal on `data/` and `_manifests/`, which the app writes once; the bucket root files, thumbnails, catalog copies and restore lists stay writable. moto does not evaluate the conditions, so the tests evaluate the template's policy against the requests the app sends; the maintainer checks once on a real account |
| Sign-in is `aws login` only; 90-day sessions next; access key in the backlog (2026-12-17) | AWS documents no sign-in client for other apps, so the in-app button is dropped. A built-in Identity Center sign-in and device code are dropped: Identity Center is harder to set up than the stack's IAM user and its sessions cannot reach admin. `aws login` sessions of up to 90 days (since 2026-12-14) cut sign-ins to a few a year; admin keeps a recent-MFA rule. An access key stays possible later, for `IceDepotUser` only |
| A **Sign in to AWS** button that runs `aws login` (2026-12-22) | Reverses the button dropped on 2026-12-17. AWS still documents no sign-in client for other apps, so IceDepot starts the AWS CLI's own command: AWS's page, its client and its files, and no password, code or key passes through IceDepot. The region comes from a fixed list and nothing goes through a shell. A question IceDepot does not know gets no answer, and another person's sign-in is replaced only when the person says so |
| A **Sign out** button that runs `aws logout` (2026-12-23) | A sign-in lasts up to 90 days, so the app must be able to end it. The AWS CLI removes its own file for the one profile, and IceDepot refuses every key it still holds in memory. An upload is stopped first, at most one minute, so that signing out always ends. AWS is not told by `aws logout`. Ending the session there needs a right the IceDepot user does not have, so the page shows an administrator how; giving that right in the setup stack stays possible later |
| MFA device changes need a sign-in with MFA from the last 15 minutes; root assigns the first device (2026-12-18) | A copied `aws login` sign-in can last 90 days. If it could add an MFA device, it could sign in again with that device and reach `IceDepotAdmin`, which only checks for a recent MFA sign-in. IAM cannot tell a user's first device from a second one, so the first is assigned by root, in the root sign-in that creates the stack. Letting only root assume `IceDepotAdmin` was the other option; it would make root the admin sign-in, which the plan avoids. |
| How old the MFA sign-in may be for a delete is the user's choice, kept as a tag on the IAM user and enforced by AWS (2026-12-26) | The maintainer asked for it: 12 hours was in the way. A setting in the app alone would not stop a copied sign-in used outside the app. A tag that the trust policy reads keeps AWS in charge, needs one update of the stack instead of one per change, and can be changed only in a sign-in with MFA from the last 15 minutes. See section 27 |
| The everyday IAM user sees the names in the bucket without switching role (2026-12-26) | The maintainer asked for it: the S3 console showed nothing until a role was chosen. Names only: the same user can switch to `IceDepotUser`, which can do more, so a copied sign-in gains nothing |
| No GPL code in the default install; ffmpeg opt-in (2026-12-17) | IceDepot is Apache-2.0 and a packaged app must not take on GPL duties. `pillow-heif` ships x265 and `imageio-ffmpeg` ships a GPL build of ffmpeg, so neither is required. Media metadata is read from the files in pure Python; macOS Quick Look makes HEIC and video thumbnails; on Windows and Linux, HEIC photos get no thumbnail for now and video thumbnails need an ffmpeg the user installs (system-wide or the `video` extra, never in a bundled installer) |
| One summary email per restore basket | S3 sends one event per object: 40 photos would mean 40 raw emails |
| Restore baskets in their own local file, at most 1,000 files each (2026-12-17) | Catalog sync compares the catalog's content and may replace it, so restore state is kept apart in `restores.sqlite`. The cap keeps the restore email function, which checks each file of a basket, within its time limit; a bigger restore is several baskets |
| Delete from the archive removes every version, and writes a deletion record first (2026-12-18) | Versioning would keep a deleted original 180 more days at full price, so the delete removes all versions and delete markers through the MFA-guarded admin role; the everyday role still cannot delete. A record under `_deletions/` lets a rebuild or another computer's merge leave the file out instead of calling it missing. Thumbnails stay while another file has the same content. The person types `delete` after seeing the list and the early-deletion charge (the storage of the days left of the 180-day minimum); there is no skip option. No template change: the admin role already had these rights |
| Downloads go straight to their final file name, created only where no file exists (2026-12-17) | Safety rule 2 forbids renaming a temporary file, so a download is written with an exclusive create, resumed with a `Range` request when it stopped, and a copy whose SHA-256 differs is reported and left for the user to delete. The free download allowance is counted from IceDepot's own downloads on each computer, since the app cannot see the account's other transfers |
| A list of folder reviews on the archive page, saved on this computer only (2026-12-22) | Folders can be added while others are read or uploaded. A synced list could make one computer upload what was chosen on another, so it never enters the catalog. A folder is checked again just before its upload, and after a restart the person is asked again |
| Moving a file only changes where IceDepot shows it (2026-12-23) | S3 cannot rename an object in Deep Archive: a real move is a restore (up to 48 hours), a copy and an admin delete of what may be the only copy. A second place in the catalog, with a record in the bucket for each move, gives the same view, is instant and free, and can be undone. The path archived from stays, so "already archived" and "safe to delete" keep working. A real move can be added on top later |
| Deleting a folder removes places; the archived copy goes with the last one (2026-12-23) | The same content is stored once, however many folders it was found in, so deleting one folder must not take a file out of another. A file with another place is shown there, with the move and deletion records that exist already, so no new kind of record and no new catalog version. Another computer's records can hold that other place: the catalog is synced first, and nothing is deleted unless the plan is still the one shown |
| Saved previews have a size limit, and the least recently used go first (2026-12-23) | They are copies IceDepot downloaded itself and can download again, and without a limit they slowly fill the disk. The limit is 5 GB unless the user chooses another one. Removing them is a second, narrow exception to safety rule 2, held in one module and named in the safety test |
| Files are saved in a folder path the user chooses, kept in the key too (2026-12-25) | "Collection" was one more word to learn and allowed one level only. The catalog keeps its two fields (the first name of the path, and the rest), so nothing stored changes and an older IceDepot reads the new keys. Files that are in the archive already stay where they are shown |
| Help is a panel in each page, opened by the browser itself; the guide stays on GitHub (2026-12-25) | Long explanations on the pages were not read. A panel works without JavaScript and with the keyboard, and loads nothing. No tour that opens by itself, no screenshots in the app. Warnings on deleting, costs and "safe to delete" stay on the page where the user decides |
| Share links limited to the session lifetime | Presigned URLs made with short-lived credentials stop working when those credentials expire |
| Catalog sync and write lock for several computers | The archive is often used from more than one computer |
| Spec-driven workflow with OpenSpec (chosen 2026-12-10, added to M0 on 2026-12-16) | One living spec plus change proposals reviewed as deltas fits the "update the spec in the same pull request" rule; light enough for a solo weekend project. Spec Kit to be tried on one feature only, for workshops; BMAD and Kiro set aside |

---

## 19. References

- AWS S3 archival storage classes (overhead, multipart, minimum duration): https://docs.aws.amazon.com/AmazonS3/latest/userguide/archival-storage.html
- Restoring archived objects: https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects.html
- S3 pricing: https://aws.amazon.com/s3/pricing/
- `aws login` (console credentials for local development): https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html
- IAM user sign-in duration (up to 90 days for `aws login`): https://docs.aws.amazon.com/IAM/latest/UserGuide/id_users_signin-duration.html
- uv tools (`uvx`): https://docs.astral.sh/uv/guides/tools/
- pillow-heif: https://pypi.org/project/pillow-heif
- osxphotos: https://github.com/RhetTbull/osxphotos
- Arq 7 data format (for comparison): https://www.arqbackup.com/documentation/arq7/English.lproj/dataFormat.html
- Froster (archive tool idea for "where did my files go" notes): https://pypi.org/project/froster
- AWS Storage Browser for S3 (does not support Deep Archive): https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-browser.html
- rclone S3 backend: https://rclone.org/s3/
- S3 object integrity and checksum types: https://docs.aws.amazon.com/AmazonS3/latest/userguide/checking-object-integrity-upload.html
- boto3 credentials, including console sign-in sessions: https://docs.aws.amazon.com/boto3/latest/guide/credentials.html
- S3 presigned URL lifetime: https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html
- imageio-ffmpeg: https://pypi.org/project/imageio-ffmpeg

---

## 20. Build brief for Claude Code

**How to work**
- Build one milestone at a time, starting with M0. Stop at each exit criterion for the maintainer to review before starting the next.
- Core first: every feature is a function in `core/` with tests, then a CLI command, then a web page.
- Read the current documentation for every item in "Check at build time" before relying on it. Do not trust memory for AWS behaviour or prices.
- Every story or task is an OpenSpec change: `/openspec-propose`, the maintainer reviews the proposal, delta specs and tasks, then `/openspec-apply-change`, then `/openspec-archive-change` on the same branch before merge, so `openspec/specs/` always describes what `main` does.
- At the start of each milestone, turn that milestone's part of `docs/SPEC.md` into requirements through those changes, without dropping details. From then on `openspec/specs/` is the source of truth for behaviour; `docs/SPEC.md` is the reference for context, roadmap and decisions, updated in the same pull request only when the plan itself changes. Do not diverge silently.

**Repository layout**
```
icedepot/
├── pyproject.toml            entry point: icedepot = icedepot.cli:app
├── CLAUDE.md                 commands, conventions, the safety rules below
├── src/icedepot/{cli,web,core,integrations}/
├── src/icedepot/aws/icedepot-setup.yaml   the setup stack, bundled so the app can offer it
├── docs/SPEC.md              this file (product plan and decision log)
├── openspec/config.yaml      project context and rules for every change
├── openspec/specs/           living specs: what main does today
├── openspec/changes/         open change proposals; archive/ for finished ones
├── .agents/skills/openspec-*/  OpenSpec skills (committed)
├── .claude/skills/openspec-*   symlinks to .agents/skills/, so Claude Code finds them
└── tests/{unit,integration,fixtures}/
```
Commands: `uv sync`, `uv run pytest`, `uv run ruff check`, `uv run mypy src/icedepot/core`, `uv run icedepot`, `openspec validate --all --strict`.

**Engineering setup (story S9, first task of M0)**
| Item | Setup |
|---|---|
| Project | `uv init --package`, src layout, `pyproject.toml` with dependency groups (`dev`), optional extras (`apple-photos`, `raw`), `uv.lock` committed, Python 3.11.5+ |
| One command | `uv run poe check` (or a Makefile) runs format check, lint, type check and tests, exactly as CI does |
| Lint and format | ruff (lint and format), configured in `pyproject.toml` |
| Types | mypy strict on `core/`, normal elsewhere |
| Tests | pytest, pytest-xdist (one process per CPU core in `poe check`), pytest-cov, moto; markers `slow` and `aws` (real bucket, skipped unless `ICEDEPOT_TEST_BUCKET` is set); coverage of `core/` reported, 85% target |
| Hooks | pre-commit with ruff and gitleaks |
| Specs | OpenSpec 2.x (`brew install openspec`, or npm with Node.js 22.20+); `openspec init --tools claude --scope project`; skills committed under `.agents/skills/`, with symlinks in `.claude/skills/`; `openspec/config.yaml` context points to `docs/SPEC.md` and the safety rules |
| CI `ci.yml` | astral-sh/setup-uv with cache, `uv sync --locked`, the one-command check, matrix as in section 13, dependency audit (pip-audit), license check, OpenSpec validation on Linux (`openspec validate --all --strict`) |
| CI `release.yml` | on tag: build, trusted publish to PyPI, GitHub release |
| Commits | Conventional Commits (`feat:`, `fix:`, `docs:`); one OpenSpec change and one pull request per story or task, even when working alone, so CI runs before `main` changes |
| Versions | Semantic versioning, alpha releases `0.1.0a1` during M0 to M1 |

**CLAUDE.md** (written in M0, kept short, updated whenever a rule changes)
- What IceDepot is, in three lines, and a pointer to `docs/SPEC.md`.
- The commands above, and that `uv run poe check` must pass before any commit.
- The five safety rules below, word for word.
- Conventions: core has no web imports; every feature is core function, test, CLI command, then web page; no new dependency without saying why; vendored assets only.
- How to work: one milestone at a time; each task is an OpenSpec change (propose, wait for the maintainer's review, apply, archive) in its own pull request; behaviour lives in `openspec/specs/`, the plan and decisions in `docs/SPEC.md`; never edit `openspec/specs/` by hand outside an archive.

**Safety rules (this app moves people's only copies)**
1. Tests and development runs use temporary folders and moto. Never a real user folder and never a real AWS account, unless the maintainer has set `ICEDEPOT_TEST_BUCKET`.
2. No code path deletes, moves or trashes a local file. The app only reads local files: it copies them to the archive and makes thumbnails. Removing local copies is done by the user, outside the app. Two exceptions, both for IceDepot's own copies: the Apple Photos import removes the copies it exported itself into its own staging chunk folder, once each is verified in the archive (never anything in the Photos library or elsewhere on disk), unless the user passes `--keep-staging`; and the copies of previews that IceDepot downloaded into the `previews` folder of its app data folder are removed, least recently used first, to keep them within the limit in Settings (never another file there, and nothing in the bucket).
3. No code path overwrites or deletes an object under `data/`, except the admin delete feature, which always asks the user to confirm first.
4. Never ask for, print, log or store AWS secrets. Credentials come from the boto3 chain only.
5. No network calls except to AWS endpoints. All web assets are vendored.

**Check at build time**
- boto3 with the CRT extra reads `aws login` sessions and refreshes them (awscrt 0.30.0 or newer).
- `AssumeRole` from an `aws login` session into `IceDepotUser`.
- Full-object CRC64NVME on single and multipart uploads through s3transfer, and what HeadObject returns for a Deep Archive object.
- moto support for Deep Archive restore and for checksums. Where it falls short, isolate the gap behind a small interface and cover it in the real-bucket test.
- Pillow wheels for macOS arm64, macOS x86-64 and Windows x86-64 on Python 3.11 to 3.13; `qlmanage` on macOS for HEIC and video thumbnails.
- Current S3 prices for the cost estimator. Rates live in one data file with the date they were checked.

**Done means** the milestone's exit criterion is met, tests pass on the macOS and Windows runners, the spec and README match the code, and nothing from the non-goals list has been added.

---

## 21. Changes from the pre-build review (2026-12-10)

| Area | Change |
|---|---|
| Upload integrity | Verification uses a full-object CRC64NVME checksum; SHA-256 stays as the file's identity (sections 5.1, 7) |
| Sign-in | boto3 needs the CRT extra for `aws login`; the app works through the `IceDepotUser` and `IceDepotAdmin` roles (6, 9, 10.1) |
| Restore emails | One summary email per basket through a small Lambda function, instead of one raw email per object (4.4, 5.3, 9) |
| Share links | Limited to the sign-in session lifetime, not 7 days (4.4) |
| Video metadata | Read the MP4/MOV boxes in pure Python, so dates work without ffmpeg (6) |
| Cloud-synced folders | New section 5.5: cloud-only files, Google pointer files, cloud trash still counting against quota |
| Several computers | New section 8.1: catalog generation, sync on start, write lock |
| Free space | Separate confirmation step, keep by default, re-check each file before the Trash, send2trash (4.1, 5.1, 6) |
| Small-file packs | Deferred to after 1.0 (4.1, 7, 14) |
| New v1 features | Never-overwrite rule, duplicate aliases, dry run, keep-awake, delete from the archive, `icedepot.json` marker |
| Priorities and roadmap | Aligned: map view, duplicate finder, cost dashboard and restore drill are now Could; free-download mode, RAW, pause and resume, audit report have a milestone |
| Build handoff | New section 20, build defaults on every open question (17), AWS non-affiliation notice (16) |
| Repository and engineering | Stories S8 to S10; open-source files, GitHub settings and going-public checklist (16); engineering setup and CLAUDE.md content (20); CI cost plan while private (13); no PyPI placeholder, first alpha at the end of M0 (12); M0 grows to 1 weekend |

---

## 22. No local deletes (2026-12-16)

The app never deletes, moves or trashes a local file, in any story, apart from the Apple Photos import's own staging copies once verified (5.4, added December 18, 2026) and its own saved copies of previews when they pass their size limit (5.2, added December 23, 2026). It only reads local files: it copies the selected files and folders to Deep Archive, makes thumbnails and previews, verifies every object and reports which local copies are safe to delete. The user deletes them outside the app. This replaces the "move to the Trash after verification" flow, including the "Free space" row of section 21.

| Area | Change |
|---|---|
| Summary, goals, gap | Archive and verify, then the user deletes; no "move and free space" by the app (0, 1, 2) |
| Story S1 | The report says which originals are safe to delete; the user deletes them (3) |
| Archive flow | Step 9 is now "Safe to delete": re-check size and modified time, list verified files and folders, save the "where did my files go" note where the user chooses (4.1, 5.1) |
| Delete from the archive | Stays (admin only): removes the object, its `_thumbs/` thumbnails and previews and its catalog entry, and always asks for confirmation first (4.4) |
| Chunked mode | Pauses between chunks while the user frees space (4.5, 5.5) |
| Libraries and catalog | send2trash dropped; `batches.local_action` dropped (6, 8) |
| Safety | Rules 2 and 3 rewritten; safety tests check that no code path deletes, moves or trashes a local file and that archive deletes ask first (13, 20) |
| Roadmap and risks | M1 delivers the "safe to delete" report and note instead of "move to Trash" (14, 15) |

---

## 23. Sign-in without keys (2026-12-16)

A person who is not technical can set up and use IceDepot: root approves the setup stack once, the stack creates the everyday sign-in identity, and every sign-in happens on AWS's own page in the browser. No access key is shown, copied or stored, and nobody creates an IAM user by hand.

| Area | Change |
|---|---|
| Users | The primary user has or can create an AWS account and need not be technical (3) |
| Setup stack | Creates an IAM user for everyday sign-in (name parameter, default `icedepot`; typed password, changed at the first sign-in); roles trust that user plus the account; needs `CAPABILITY_NAMED_IAM`; template moves into the package (9) |
| Getting the template | Local download plus console upload while private; "Launch stack" link from a public S3 copy after going public; `icedepot setup aws` saves the same file from the command line; the app never deploys the stack (9.1, `docs/going-public.md`) |
| Sign-in | Browser sign-in as the everyday IAM user is the main v0.1 mode, run by IceDepot if AWS allows it, otherwise `aws login` (10.1, open question 11) |
| Roadmap | The M0 exit criterion starts from a fresh AWS account (14) |
| Layout | The template path in section 20 |

---

## 24. Sign-in plan simplified (2026-12-17)

`aws login` is the one supported sign-in. Ideas that will not come are taken out of the plan, and longer sign-ins come next.

| Area | Change |
|---|---|
| Sign-in modes | `aws login` only (since 2026-12-22 also from a button in the app); other boto3 sessions work but are not supported; 90-day sign-in planned for M1; access key in the backlog, decide later (10.1) |
| Dropped | In-app "Sign in with AWS" button (open question 11 closed); built-in Identity Center sign-in and device code; `keyring` and "remember me" refresh tokens (6, 10.2, 14) |
| Admin | Sessions without MFA never reach `IceDepotAdmin`; with 90-day sessions, an MFA-age limit keeps admin behind a recent MFA sign-in (9, 10.1); how recent is the user's choice since 2026-12-26 (27) |
| Backlog | Rows for the 90-day sign-in and the access key (4.6) |

---

## 25. Smaller previews with a choice of size, PDF thumbnails and file icons (2026-12-19)

Previews stay, smaller by default. The user picks the larger size per archive. Earlier previews keep working.

| Area | Change |
|---|---|
| Photo previews | 512 px by default (`p512`), 1024 px when chosen (`p1024`); `p1600` no longer made but still shown, synced and deleted (4.2, 7) |
| Video clips | 480p, the first 5 seconds by default (`clip480-5s`), 10 seconds when chosen (`clip480`, as before) (4.2, 7) |
| Mixing | One archive holds any mix; viewers use the largest still and the longest clip each file has (7) |
| PDFs | First page as `s256` and, with photo previews on, `p512` or `p1024`; drawn by pypdfium2 in a separate process; new dependency pypdfium2 (Apache-2.0 or BSD-3-Clause) (4.2, 6) |
| Icons | Files with no thumbnail show an icon of their type, or the "unknown" icon (4.3) |
| Cost | Previews example updated: about 2 GB and $0.05 a month for 20,000 photos and 1,000 videos with the defaults (11) |

---

## 26. Files to leave out, and four features dropped (2026-12-25)

The last open feature of the plan is built, and the backlog is closed.

| Area | Change |
|---|---|
| Files to leave out | By name, type and size, in Settings and with `icedepot settings`, on top of the built-in list, which always applies (4.1). They count for folders, not for files chosen one by one nor for the Apple Photos import |
| Safe to delete | After an archive run, a file left out is never called safe: the run did not read it. `icedepot report`, which compares size and date only, calls it safe when it was archived before and did not change |
| Dropped until there is a real need | RAW thumbnails; tags, notes, favorites and saved searches; iCloud for Windows as a source; Glacier Instant Retrieval as a choice. They stay written down, and come back only when the maintainer asks for one of them (4.2, 4.3, 4.5, 14) |

## 27. How long a sign-in can delete, and the bucket in the console (2026-12-26)

| Area | Change |
|---|---|
| The choice | 1 day (default), 3, 7, 14 or 30 days, or as long as the sign-in lasts. In Settings and with `icedepot delete-sign-in`. It is for deleting only: archiving and restoring need no MFA |
| Where it is kept | The tag `icedepot-delete-sign-in` on the everyday IAM user. The trust policy of `IceDepotAdmin` has one statement for each value. No tag, or another value: 1 day. A list and not any number, because IAM compares numbers with fixed values only, and takes 2,048 characters for a trust policy |
| Changing it | `iam:TagUser` on the user itself, this key and these values only, with MFA from the last 15 minutes; two explicit Deny statements as for MFA devices. So a copy older than 15 minutes can give itself neither more time nor an MFA device. A newer copy can do both |
| What it costs | Somebody with a copy of the sign-in can delete the archive for good, all versions, until the chosen time is over: up to 90 days with "as long as you are signed in". The typed word `delete` does not stop them. The pages and the guide say so |
| Older stacks | Keep their 12 hours. `iam:ListUserTags` is refused there, which is how IceDepot knows, and Settings gives the steps to update the stack once |
| The S3 console | The everyday user may call `s3:ListAllMyBuckets`, and `s3:ListBucket` and `s3:GetBucketLocation` on this bucket. No read of a file |
| To check on a real account | AWS's documents do not say from when `aws:MultiFactorAuthAge` counts in an `aws login` session, whose keys are renewed every 15 minutes, nor that `aws:PrincipalTag` is in it. Without the tag the limit stays 1 day, which is harmless. But if the age counted from each renewal, it would never pass 15 minutes: no limit of days would hold, and a copied sign-in could change the choice and add its own MFA device at any time (the H1 finding of the full audit, true before this change too). The check deletes nothing: sign in with the MFA code, wait 20 minutes, save another choice. AWS must refuse. If it saves, only the end of the sign-in limits a delete: set `SignInDays` low and change the rules. Also, that a shorter choice reaches sign-ins already made: AWS says that its permissions are read anew at each request, but does not name tags. It holds if a delete works more than a day after choosing 7 days, without a new sign-in in between |
