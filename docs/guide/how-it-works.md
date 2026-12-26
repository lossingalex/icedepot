# How it works behind

[Guide](README.md) · **This page is for technical users** who want to know what IceDepot does with their files and their AWS account.

## In short

IceDepot is a Python program that runs on your computer. It serves its pages on your computer only (127.0.0.1) and talks to Amazon S3 with your own short-lived sign-in. There is no IceDepot server. The state is in two places: your bucket, and an SQLite catalog on your computer that can be made again from the bucket.

## In the bucket

| Where | What | Storage class |
|---|---|---|
| `data/<folder of the archive>/<path>` | Your files, one object each, with their original names | Deep Archive |
| `_thumbs/` | Thumbnails, previews and video clips, named by the SHA-256 of the original | Standard |
| `_manifests/` | One list per archive run: key, size, SHA-256, dates, details | Standard |
| `_catalog/` | The newest 10 copies of the catalog | Standard |
| `_moves/` | One record per move in Folders, per empty folder made or removed, and for files that stay when a folder is deleted | Standard |
| `_restores/` | The files of each restore request, for the email | Standard |
| `_deletions/` | One record per group of deleted files, so a rebuild leaves the files out | Standard |
| `icedepot.json` | Marks the bucket: layout version, newest catalog, lock | Standard |
| `README.txt` | How to get the files back without IceDepot | Standard |

Objects under `data/` are never renamed or changed. Moves in Folders are recorded beside them.

## On your computer

The app data folder holds IceDepot's own files, never yours:

- macOS: `~/Library/Application Support/IceDepot`
- Windows: `%LOCALAPPDATA%\IceDepot`
- Linux: `~/.local/share/IceDepot`

| File | What it holds |
|---|---|
| `catalog.sqlite` | The catalog: files, other places, photo details, previews, search index |
| `reviews.sqlite` | Your list on the Archive page, with the hashes read so far. Never sent to the bucket |
| `restores.sqlite` | Restore baskets, requests and downloads |
| `catalog-before-sync-*.sqlite` | Your old catalog, kept each time a sync merged changes of two computers. About 60 MB for 60,000 photos. Nothing uses these copies later: you can delete them yourself |
| `catalog-sync.json` | Which catalog of the bucket this computer last matched |
| `previews/` | Previews already fetched, 5 GB at most unless you choose another limit |
| `config.toml` | Your settings: the region, the setup steps you marked as done, the limit on the previews, the files to leave out. No secrets |
| `logs/` | Messages of the background service |

Set `ICEDEPOT_DATA_DIR` to use another folder.

When `previews/` takes more than its limit, IceDepot removes the copies shown longest ago until it is 90% full. Copies shown in the last 5 minutes stay. It removes only files it saved there itself, recognised by their folder and name, and never follows a link. The room is counted in the background, now and then, so the folder can be a little over its limit for a moment.

## How a file is verified

1. IceDepot reads the file and computes its SHA-256.
2. It uploads the file with a CRC64NVME checksum of the whole file, which S3 checks on arrival. Files above 64 MiB go up in parts. The SHA-256 is computed again on the way: when the file changed since step 1, nothing is stored.
3. It asks S3 for the size, checksum, storage class and SHA-256 of the stored object and compares them.
4. Only then does the catalog say *verified*.

A local file is **safe to delete** when the catalog has a verified object for that path in the current bucket, and the size and modified time of the file are still those recorded. A folder is safe only when everything in it is, apart from system files such as `.DS_Store`.

The page of an archived folder and its note look at the archive first, so files deleted from another computer count, also when that delete was cut off. When something changed, they sync the catalog. When that is not possible (no connection, another computer at work, or no answer within 5 seconds), they say when the catalog last matched the bucket.

## Why an archived file cannot be replaced

- Every upload under `data/` says "only if no object has this name" (`If-None-Match`).
- The bucket policy refuses any upload there without that condition, for every sign-in, root included.
- The everyday role is denied deletes under `data/`.
- The bucket keeps older versions for 180 days.

Deleting is the one exception. It goes through the `IceDepotAdmin` role, which needs a sign-in with MFA in the last 24 hours ([you can choose longer](../aws-access.md#how-long-you-can-delete-after-a-sign-in), and AWS enforces it), and always asks you to type `delete`. A file found in several folders leaves the archive only with its last one.

The name of a deleted file does not vanish at once. It stays in the newest 10 copies of the catalog until newer ones replace them, and in the lists of runs and the move and delete records in the bucket. Its small preview, if you looked at it, stays in `previews/` on this computer until the limit removes it.

## Several computers

`icedepot.json` holds the number of the newest catalog and a lock. Uploads, deletes and catalog copies take the lock, which lasts 15 minutes and is renewed every 5. A run that lost its lock stops before the next file.

A sync downloads the bucket's catalog, sends the local one, or merges both when both changed. Moves need no lock: they are records that every computer follows in the order S3 received them.

## Previews

| Kind | What is made |
|---|---|
| Photo | A 256 px thumbnail and a preview of 512 px (or 1024 px), WebP |
| PDF | The same, of the first page |
| Video | A still, a thumbnail, and a clip of 5 (or 10) seconds, 480p H.264 with sound |

The clips and pictures carry no date, place or device. The details of a photo (date, camera, place) are in the catalog and in the lists in the bucket. A preview that fails never stops an archive. Which system makes which preview is under [Limitations](../../README.md#limitations).

## Prices

The prices come with IceDepot, with the date they were checked, so an estimate makes no network call. They count the upload requests, the storage with the 40 KB that AWS adds per archived object, the previews in S3 Standard, and the 180-day minimum of Deep Archive. Amounts are rounded up to the cent.

## Security of the local pages

- The server listens on loopback only (127.0.0.1 and ::1). A phone gets [a small server of its own](phone.md), and only while you turn it on. The link of each start carries a token of its own, kept in a cookie of your browser.
- Host and Origin checks, a CSRF token on each form, and a strict Content Security Policy keep other sites out. The pages load nothing from the internet.
- AWS credentials stay in the IceDepot process and in the AWS CLI's own files. The browser never gets them.
- No telemetry. IceDepot itself connects only to AWS.

## Learn more

- [Who can do what in AWS](../aws-access.md): every resource, role and permission of the setup.
- [The specifications](../../openspec/specs/): how each part behaves, in detail.
- [The project plan](../SPEC.md): the reasons and decisions.
- [Contributing](../../CONTRIBUTING.md).
