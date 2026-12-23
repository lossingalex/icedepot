# IceDepot

[![CI](https://github.com/lossingalex/icedepot/actions/workflows/ci.yml/badge.svg)](https://github.com/lossingalex/icedepot/actions/workflows/ci.yml)

IceDepot archives your photos, videos and other files to **Amazon S3 Glacier Deep Archive** (about $1 per TB per month), verifies every file, and lets you browse, search and preview the archive without restoring anything.

- **Never deletes your local files.** IceDepot only reads them (the only files it removes are its own temporary copies from the Apple Photos import, once verified): it copies them to the archive, makes thumbnails and checks every upload. Then it tells you which local copies are verified and safe to delete, and you delete them yourself.
- **Browse without restoring.** Thumbnails and previews live in normal S3 storage, so the archive can be scrolled and searched instantly while the originals stay in Deep Archive.
- **Your files stay plain.** One S3 object per file, original names and folders kept, and a README in the bucket. Anyone can recover the files with the AWS console or CLI, even without IceDepot.
- **Cost-aware.** Every upload and restore shows its cost first.

## Status

**Pre-alpha.** IceDepot is being built in the open and is not ready for real data yet. Nothing has been released. The plan, roadmap and decisions are in [docs/SPEC.md](docs/SPEC.md).

## Install

IceDepot needs [uv](https://docs.astral.sh/uv/), which also installs Python for you. Install it first with uv's [official installer](https://docs.astral.sh/uv/getting-started/installation/) (macOS, Linux and Windows), or on macOS with `brew install uv`.

Not released yet. Once the first alpha is on PyPI, you will run it with [uv](https://docs.astral.sh/uv/):

```sh
uvx icedepot
```

Until then, run it from a clone of this repository:

```sh
git clone https://github.com/lossingalex/icedepot.git
cd icedepot
uv sync
uv run icedepot
```

IceDepot starts a small web server on your own computer (127.0.0.1 only) and opens it in your browser. The link it prints works only for that run. Press Ctrl+C to stop it. Use `uv run icedepot serve --no-browser` to print the link without opening a browser.

### Set up your AWS archive

You do this once, in your own AWS account. It takes about 15 minutes.

1. Start IceDepot and press **Set up your archive** on its overview. The setup page has these steps in four parts, marks the parts it finds done by itself, and lets you mark the others. Or run `uv run icedepot setup aws`, which saves the setup template as `icedepot-setup.yaml` and prints the same steps.
2. Sign in to the AWS console with your account email (the root user) this one time, and create the stack from the template in CloudFormation. It makes the archive bucket and an everyday IceDepot user. You choose that user's password on AWS's page; IceDepot never asks for it. The stack also lets that user's `aws login` sign-in last up to 90 days (the **SignInDays** field, 90 by default, 0 for AWS's default of 12 hours), so you sign in a few times a year instead of every 12 hours.
3. Still signed in as root, turn on MFA for your IceDepot user: open **IAM**, **Users**, your IceDepot user, **Security credentials**, **Assign MFA device**. Root adds the first device, because your IceDepot user can change its own MFA devices only within 15 minutes of a sign-in with MFA (so a stolen sign-in cannot add one of its own). Copying, browsing and restoring work without MFA; deleting from the archive and changing bucket settings need it, with a sign-in with MFA in the last 12 hours. Then sign out of root and sign in to the console as your IceDepot user once, to choose its new password.
4. Install the [AWS CLI](https://aws.amazon.com/cli/) (version 2.32 or newer), then press **Sign in to AWS** in IceDepot, choose the region of your archive, and sign in as your IceDepot user on the AWS page that opens. In a terminal, `aws login` does the same. If you turn on MFA later (as root, the same way), sign in again.
5. Press **Check again** on the setup page, or run `uv run icedepot status`. The **Health** page and that command show who is signed in, whether MFA is on, and whether your bucket is set up safely.

IceDepot never stores AWS keys or passwords. It uses the sign-in `aws login` keeps on your computer. A long sign-in is a file on that computer: a copy on another computer may give the same access until it ends, so on a shared computer keep the sign-in duration short ([docs/aws-access.md](docs/aws-access.md#how-long-a-sign-in-lasts)).

If you set up IceDepot before the bucket policy that refuses replacing archived files (December 17, 2026), `icedepot status` warns "Archived originals cannot be replaced". Update your `icedepot` stack in CloudFormation: select it, choose **Update**, **Replace existing template**, upload the latest template (`uv run icedepot setup aws` saves it), keep every parameter (**Use existing value** for the password), tick the IAM acknowledgment, and **Submit**. Your bucket and files are kept; only the policy is added and both roles may read it.

If you set up IceDepot before the 90-day sign-in: update your `icedepot` stack in CloudFormation with the new template and keep **SignInDays** at 90 (it sets the sign-in duration and adds the 12-hour MFA rule for admin), then run `aws login` again. `icedepot status` and the **Health** page show how long your sign-in lasts.

### The overview

The first page shows how many files are archived, their size, what storing them costs a month, and the files of each year. Below are the things that wait for you (restored files to download, folders to clean up after their upload, an upload that ended early), the last runs, and one line each on the bucket, the catalog and the audit. These numbers come from this computer's own records, so they are there without a sign-in too. `uv run icedepot status` prints the total. The last line, and the bottom of the menu, lead to **About IceDepot**: the disclaimer in plain words, the version, the license and where to give feedback.

### Archive from the page

The page IceDepot opens has **Archive**, in four steps. **Choose**: type the folder's path, pick it with IceDepot's own folder browser (on Windows it also lists your drives), or press **Choose in Finder** on macOS or **Choose a folder** on Windows to use the system's own folder dialog. On macOS you can also drag a folder, or files of one folder, from the Finder onto the page. The files go to a collection named after the folder; to use another name, pick one of the collections you already have in **Collection name**, or type a new one. To archive only some files of a folder, tick them in the folder browser, press **Choose files in Finder** (**Choose files** on Windows), or type the path of one file. Folders archived before are listed, to add their new files with one click. The folder goes to **Your list**, and you can add the next one right away: IceDepot reads them in the background, up to 4 side by side. **Review**: when a folder is read, the list and its own page show what IceDepot would upload, what is already archived, the copies and the estimated cost, without uploading anything. The page of a folder has the other folders of the list at its top, with how far each one is, so you can go from one to the next. The upload button names the price. Press it on several folders and they are uploaded one after the other. **Remove** only takes a folder off the list: its files, here and in the archive, stay as they are. **Upload**: the page shows the bytes sent, the time left and **Pause**; **Stop after this file** ends the run, and **Go on with this folder** carries on. Just before the upload IceDepot looks at the folder again: when something changed since the review, it uploads nothing and shows you the new numbers. **Clean up**: what is safe to delete, checked again each time you open the page, a "where did my files go" note to download, and **Show in Finder** (**Show in File Explorer** on Windows) to delete the files there yourself. It runs the same steps, with the same checks, as `archive` below. The progress moves on its own with JavaScript, and the page reloads itself without it. Keep the terminal running IceDepot open until the run ends. The list is saved on this computer only: after a restart, reviews are still there and one that was cut short goes on where it stopped, but nothing is uploaded until you press the button again.

### See what a folder holds

`uv run icedepot scan <folder>` lists the files IceDepot would archive from a folder, with their total size. It skips system files such as `.DS_Store`, links, Google Docs pointer files (`.gdoc`, `.gsheet`: export those documents first) and photo libraries, and it shows files that are only in iCloud or Google Drive and not yet on this computer. Add `--hash` to read every file, compute its SHA-256 and find duplicates inside the folder; this downloads cloud-only files, so IceDepot first checks that they fit on the disk (for a folder larger than the free space, see [chunked mode](#archive-a-large-icloud-drive-or-google-drive-folder)). The scan only reads: it never changes, moves or deletes a file, and it makes no AWS call.

### See what an archive would do

`uv run icedepot archive <folder> --dry-run` scans and hashes the folder, then shows what archiving it would do: how many files and bytes would be uploaded, which are already in the archive, which are copies of archived files (recorded as other paths, not uploaded again), and which would get a ` (2)` added to their name because a different file already holds that name in the archive. Files go to `data/<collection>/<path in the folder>`; the collection is the folder's name unless you choose one with `--collection`. It also estimates the cost: the one-time upload requests, the storage per month, and the least the files will cost since Deep Archive bills each file for 180 days. The prices are bundled with IceDepot, with the date they were checked, for the bucket's region (US East, US West (Oregon), Ireland, Frankfurt, Singapore and Sydney); for another region IceDepot shows no amounts and says so. The estimate includes the thumbnails and previews of photos and videos, kept in S3 Standard. Nothing is uploaded and nothing is changed, and it makes no AWS call. IceDepot remembers what it archived in a catalog file, `catalog.sqlite`, in its app data folder.

### Archive a folder

`uv run icedepot archive photo.jpg video.mp4` archives only those files of a folder. They go to the same place as when you archive the whole folder, so archiving the folder later skips them.

`uv run icedepot archive <folder>` does the same, then, once you confirm the files and the estimated cost (`--yes` skips the question), uploads the files to Deep Archive one by one and checks each one: S3 verifies a checksum of the whole file on arrival, and IceDepot then compares the size, checksum and SHA-256 that S3 reports with the file. IceDepot reads each file only once while uploading, so if a file changes after it was hashed, nothing is stored and it is listed to archive again later. It never overwrites anything in the archive, and the bucket policy from the setup makes S3 refuse any upload that could replace an archived file. Copies are recorded as other paths of the archived file, and a list of everything archived in the run is saved in the bucket under `_manifests/`. After each file is verified, IceDepot makes a small thumbnail for photos (JPEG, PNG, HEIC and other common formats) and a poster frame for videos (see [Limitations](#limitations) for Windows and Linux), stores them in S3 Standard under `_thumbs/` so the archive can be browsed without restoring anything, and records the capture date (from the photo's EXIF or the video's metadata, or the file date when there is none), the size, the camera and the place in the catalog. A file whose thumbnail cannot be made is still archived, and is listed. Files that could not be archived are listed and left where they are. Your local files are only read, never changed or deleted. Before reading anything, `archive` checks that you are signed in and that the bucket is healthy.

While it hashes and uploads, `archive` keeps the computer from going to sleep on its own (with the system's `caffeinate` on macOS, and by telling Windows that IceDepot is busy), and lets it sleep again when it finishes or stops. It does not do this while it waits for your answer to its question. The screen can still turn off, and closing a laptop's lid can still put it to sleep. `scan --hash`, `archive --dry-run` and `rebuild-catalog` do the same while they work. If the computer sleeps anyway, run the same command again: `archive` skips the files it already archived. On Linux, see [Limitations](#limitations).

### Pause and limit the upload speed

`--speed-limit 10` holds the uploads to 10 megabits per second (0.1 to 10,000), so the archive does not fill your internet line; IceDepot sends each file in small blocks at that pace. In a terminal, press Enter to pause the uploads and Enter again to carry on: the pause starts after the current file, or after the current 64 MiB part of a large file, so nothing is left half sent. Ctrl+C still stops the run, and the same command carries on later. On the archive page, **Pause** and **Resume** sit next to **Stop after this file** while the upload runs, and the speed limit can be set before the upload or changed while it runs. The limit applies to the originals, not to the small thumbnails and previews, and is not saved for the next run. While paused, IceDepot still keeps the computer awake. A large file paused for more than 7 days is sent again by the next run.

### Archive a large iCloud Drive or Google Drive folder

A synced folder can hold more than your disk has room for, when most of its files are only in the cloud. `uv run icedepot archive <folder> --chunked` archives it a few GB at a time: it splits the files still to archive into chunks of at most 5 GB to download (`--chunk-size 20` for 20 GB, from 1 to 1,000), then for each chunk downloads and hashes its files, uploads and verifies them, and lists which local copies are now safe to delete. When the next chunk does not fit on the disk, IceDepot waits: it shows the space it needs, the files that are safe to delete so far, and how to free space (delete those files and empty the Trash, or make files online-only again, for example with **Remove Download** in the Finder). It checks the free space every 15 seconds and carries on by itself. IceDepot never removes a file itself. Ctrl+C stops the run, and the same command carries on later: files already archived, with the same size and modified time, are not read or downloaded again. With `--dry-run`, it shows the chunks and an upper-bound cost (every file counted as uploaded) without reading any file. The archive page does not have a chunked mode yet: when a folder does not fit, it points to this command.

### Keep IceDepot running in the background (macOS)

`uv run icedepot service install` starts IceDepot in the background, now and at each login, so an upload started on the archive page goes on after you close the terminal. It adds one LaunchAgent, `~/Library/LaunchAgents/icedepot.server.plist`, that runs `icedepot serve --background`; launchd starts it again if it stops with an error. `icedepot service open` opens the page (the server saves its one-time link in the app data folder, readable by you only), `icedepot service status` says whether it runs, and `icedepot service uninstall` stops it and removes that one file. When the service is stopped during an upload, it ends the file under way (a very large one is cut short after a minute) and gives the archive lock back. The server's output goes to `logs/server.log` in the app data folder. On Windows, the same command adds one scheduled task of your own, `IceDepot Server`, that runs `icedepot serve --background` with no window at each sign-in and starts it now; `service uninstall` stops it and deletes that task (the task file `icedepot-task.xml` stays in the app data folder). Uploads started with `icedepot archive` in a terminal still stop when the terminal closes. If you run IceDepot with `uvx`, `uv cache clean` removes the Python the service uses: run `icedepot service install` again after it. On Linux, keep `icedepot serve` running in a terminal for now.

### Import from Apple Photos (macOS)

`uv run --extra apple-photos icedepot photos import` archives items of your Photos library, then puts them in the Photos album "IceDepot: archived" so you can delete them in Photos yourself (deleting there also removes them from iCloud on every device). It needs the optional `apple-photos` extra, which installs [osxphotos](https://github.com/RhetTbull/osxphotos) on macOS only: run `uv sync --extra apple-photos` once in your IceDepot folder. Choose items with `--album NAME` (repeat for more; `icedepot photos albums` lists them), `--from` and `--to` (dates such as 2019-07-14) or `--older-than YEARS`; items already in the album "IceDepot: archived" are left out. `--dry-run` shows how many items match, their size, how many are Live Photos and how many are only in iCloud, and changes nothing.

Each run exports the oldest items, up to `--chunk-gb` gigabytes (5 by default), into a new folder under `photos-staging` in the app data folder (or `--staging FOLDER`), as `YYYY/YYYY-MM-DD/<name>`: the original (downloaded from iCloud when needed), an XMP sidecar with the Photos title, keywords, people, place and favorite, for a Live Photo its short video next to the still, and for a RAW+JPEG pair its RAW file next to the JPEG, with the same name. For an item edited in Photos, the edits are kept as a small `.AAE` file next to the original; `--edited` also exports the edited version as `<name>_edited`. The folder is then archived like `icedepot archive` does, into the collection `apple-photos` (`--collection` picks another). An item goes into the album only when every one of its files is verified in the archive; a Live Photo only when both its still and its video are, and a RAW+JPEG pair only when both files are. Bursts whose other frames Photos keeps hidden are left out and stay in Photos: IceDepot cannot export those frames, and deleting the burst could lose them. At the end, IceDepot removes the copies it exported in that run once each one is verified in the archive (both files of a Live Photo), and the chunk folder once it is empty; copies that are not verified stay, and the command lists them. Add `--keep-staging` to keep every copy. These are only IceDepot's own temporary copies: it never deletes, moves or changes anything in Photos, and nothing else on your disk. Run the command again for the next chunk; items that failed are tried again after the others. The first run asks your terminal app for access to Photos (System Settings > Privacy & Security: Full Disk Access to read the library, and Automation to add items to the album).

Live Photos are kept together everywhere: a photo and a video of 5 seconds or less in the same folder with the same name (as Photos and an iPhone copy them) show as one item with a "Live" mark in the library and the folders, the viewer plays the video from the still, and adding either one to the restore basket adds both.

### Previews without a restore

Besides the small thumbnail, `archive` makes a 512 px preview of each photo (WebP) and a 5-second preview clip of each video (MP4, H.264, at most 480 pixels on its shorter side, with sound). They are stored next to the thumbnails under `_thumbs/`, in S3 Standard, so a photo can be seen large and a video played without restoring anything from Deep Archive. The clips carry no metadata from the video: no date, place or device. `--preview-size 1024` makes larger photo previews and `--clip-length 10` 10-second clips, for that archive; `--no-previews` leaves out the photo previews and `--no-clips` the video clips. The archive page has the same choices, with the smaller ones chosen. One archive can hold previews of different sizes (archives made before this change hold 1600 px previews and 10-second clips), and every page shows each file with the largest preview it has. PDFs get a thumbnail of their first page, and a preview of it at the photo preview size when photo previews are on; the page is drawn in a separate process, so a damaged PDF never stops an archive. In the browse pages, a file with no thumbnail shows an icon of its type (document, spreadsheet, song...) or a "file" icon for a type IceDepot does not know. Previews are made the same way as thumbnails, never stop a file from being archived, and the archive summary lists any file archived without one.

`uv run icedepot preview <key>`, such as `uv run icedepot preview data/2019/clip.mp4`, fetches the largest preview of an archived file and prints where it is saved: a copy is kept in the `previews` folder of IceDepot's app data folder, so the next time it is shown without signing in. `--output <file>` also copies it to a new file (never replacing one). The local web page serves the same previews at `/previews/<sha256>/<variant>`.

### Browse the archive

The local web page shows the archive without restoring anything: **Library** has every file grouped by the month it was taken (the file date when a photo or video gives none), with links to each year, a search box and filters (type, capture dates, size, camera, collection), the same search as `icedepot search`, and **Folders** shows your collections, then their folders and files as they were on your computer. The switch at the top of **Folders** has two displays: **Thumbnails**, with large pictures, and **Tree**, with all your folders on the left, as in the Finder or Windows Explorer, and the files of the chosen one listed on the right; IceDepot keeps the one you choose. Each file shows its thumbnail; choose it to see the photo large or play the video clip, with previous and next buttons and the arrow keys. The pages read only the catalog on this computer; thumbnails and previews are fetched from the bucket the first time they are shown and then kept on this computer. In a terminal, `uv run icedepot folders [collection [folder]]` and `uv run icedepot timeline [YYYY-MM]` print the same lists.

### Sort files into other folders

In **Folders** you can sort your archive your own way. Drag a file, the files you ticked or a folder onto any other folder, in the page or in the tree. Without dragging, tick files and press **Move to…**, or open a folder and press **Move this folder**: a page shows all your folders, with a field for a new one. **Undo** takes the last move back, and **Put back where archived from**, on the same page, undoes older ones.

Moving only changes where IceDepot shows a file. The files in Deep Archive are never touched: each keeps the name and place it was archived with, and nothing moves on your computer. The sorting is there to keep the archive tidy and to make restoring easier, because a restore saves the files in the folders you see. When a name is taken in the new folder, the file you move gets a number, such as `IMG_1 (2).jpg`. Files you archive later show in the folders they have on your computer.

In a terminal: `uv run icedepot move trips/Samui phone/IMG_1.jpg --to Family/2019` (it asks first; `--to /` puts a folder at the top), and `uv run icedepot move Family/2019/Samui --back`.

For technical users: each move writes a small record under `_moves/` in the bucket, so the sorting comes back with `icedepot rebuild-catalog` and reaches your other computers with the catalog sync. Update IceDepot on every computer that uses the archive: an older version cannot read the new catalog, so it does not show the moves. It cannot lose them either: when it saves its own catalog, the next sync of an updated computer reads the records and puts the files back in the folders you chose.

### Restore files

Files in Deep Archive must be restored before they can be downloaded. On the local web page, tick files in the **Library** or **Folders** (**Select month** ticks a whole month) and press **Add to restore basket**, or add a whole folder or search at once. **Restore** shows the basket and what restoring it costs with each speed (Bulk, within 48 hours and the default, or Standard, within 12 hours): the retrieval, the requests, the temporary copy for the days you keep it (7 by default, 1 to 30) and the downloads beyond the free 100 GB per month. Each speed has its own button, which names the price: press it to request the restore. IceDepot writes the basket's list of files to `_restores/` in the bucket and asks S3 to restore each file. When every file of the basket is ready, the setup stack sends you one email for the whole basket, with the number of files, their size and the date before which to download them. That email only arrives once you have clicked "Confirm subscription" in the email AWS sent when you created the stack ("AWS Notification - Subscription Confirmation"); IceDepot cannot do that step for you. A basket whose files were all ready at once gets no email: the restore page shows them as ready straight away. Your archived files stay in Deep Archive and are never changed; the restore is a temporary copy that S3 removes after the days you chose. The page of the restore shows where each file stands, and **Check with S3 now** reads it again.

In a terminal: `uv run icedepot restore add <keys>` (or `--folder collection/folder`, `--month YYYY-MM`, `--search words`), `restore show [--tier Standard] [--days N]`, `restore request` (shows the cost and asks first), `restore status [basket]` and `restore list`. A basket holds at most 1,000 files; request a bigger restore in several baskets.

When files are ready, **Restore** shows them first, with a **Download and verify** form: choose a folder in your home folder or on another drive (a new folder in your Downloads by default; use the terminal command below for any other place) and IceDepot downloads each ready file to `<folder>/<collection>/<path>`, checking its SHA-256 against the archive while it arrives. It never replaces a file that is already there: the same file counts as done, and a different file with the same name is kept while the download gets "(restored)" added to its name. A download that stopped part way picks up where it left off the next time. A copy whose SHA-256 differs is reported as damaged and left where it is, for you to delete. On Windows, names that Windows does not allow (with `< > : " / \ | ? *`, ending with a dot or a space, or a device name such as `CON`) are restored with `_` in place of each such character, and listed after the download; the archive keeps the original names. In a terminal: `uv run icedepot restore download [basket] --to FOLDER`.

**Free-download mode** keeps downloads within the free 100 GB of internet transfer per month. IceDepot counts what it downloaded on this computer each month (it cannot see other downloads from your AWS account) and shows what is left. Tick the box when you request a restore (or use `restore request --free-only`) to request only the files that fit this month; the others stay in the basket for next month. The same box on the download form (`restore download --free-only`) stops downloading at the allowance left.

### Share a file with family

`uv run icedepot share <key>` makes a web link to one restored file that anyone can open to download it, for example to send a photo to family: `uv run icedepot share "data/2019/IMG_1.jpg" --hours 6`. The file must be restored first, since files in Deep Archive cannot be read; `--preview` shares its preview instead (video clip or large photo), which needs no restore. The link works for 1 to 12 hours (`--hours`, default 12) and then stops by itself. It ends sooner when the restored copy expires first, and the real end time is always printed. Each link can read only that one file. Downloads count toward the free 100 GB per month of data sent out of AWS, then cost about $0.09 per GB. The Share button of a file in the library does the same on the local web page. IceDepot does not keep the link. Setup stacks made before share links allow links of 1 hour only: update the stack with the current template (CloudFormation, Update, Replace the template) to get up to 12 hours.

### Which files can I delete?

At the end of every run, `archive` lists which files and folders are safe to delete: archived, verified, and with the same size and modified time as when they were hashed. A folder is safe only when everything in it is (system files such as `.DS_Store` aside). IceDepot never deletes anything: you remove the files yourself, when you are ready. Add `--note <file>` to also save a "where did my files go" note with the bucket, the key of each file and how to get files back; IceDepot never replaces an existing file with it, and refuses a path inside the archived folder, where it would be deleted with the files.

`uv run icedepot report <folder>` prints the same list later, without reading file contents. When you are signed in, it first syncs the catalog with the bucket, so a file deleted from the archive on another computer is not listed as safe here; `--offline` skips the sign-in and uses this computer's catalog as it is, and the report then says when that catalog last matched the bucket. A file whose modified time changed since it was archived is listed as changed; running `archive` on the folder again checks it by its content and remembers the result.

### Delete from the archive

`uv run icedepot delete <key>...` deletes archived files from the archive for good: every version of each file in `data/`, its thumbnails and previews under `_thumbs/` (unless another archived file has the same content and still uses them) and its catalog records. The short video of a Live Photo goes with its photo, and the plan names it. The command first syncs the catalog with the bucket, so the plan shows the paths other computers recorded, then shows what will go and the early-deletion charge: Deep Archive charges storage for at least 180 days, so a file deleted sooner is billed for the days left. Then you type `delete` to confirm; there is no option to skip the question. On the local web page, open a file in the library and choose **More**, **Delete from the archive**: it does the same for one file, after you type `delete`. Deleting works through the IceDepotAdmin role, so it needs a sign-in with MFA in the last 12 hours (`aws login` with your MFA code). Before deleting, IceDepot writes a short record under `_deletions/` (keys, sizes, SHA-256, time), so rebuilding the catalog or syncing another computer leaves the deleted files out instead of showing them as missing. It takes the archive lock and saves a catalog snapshot afterwards. If a delete stops part way (a network error or Ctrl+C), a file whose original may be gone is recorded as missing, never as archived, so it is not listed as safe to delete and the next archive run uploads it again; IceDepot says which files were deleted and which may be partly deleted. A thumbnail or preview that cannot be removed is listed and left in the bucket. Your local files are never touched. A whole folder at once is not offered yet.

A file found in several places is stored once, and the archive records every place. `uv run icedepot remove-path <key> <collection/path>` takes one of the other places out of the records and keeps the archived file. The delete page has a button for the same. Archiving that place again records it again.

### Find a file

`uv run icedepot search <words>` finds archived files by the start of words in their names and paths, in any order and ignoring accents: `icedepot search samui 2019 mp4`. Filters narrow it down: `--type photo` (or `video`, `other`), `--from 2019-01-01 --to 2019-12-31` (capture date, or the modified date when there is none), `--min-size 100MB`, `--max-size 1GB`, `--camera iphone`, `--collection photos`. `--sort` takes `newest` (the default), `oldest`, `path`, `largest`, `smallest` or `best`, and `--json` prints the results as JSON. It reads the local catalog only, without signing in, and searches the last bucket archived to on this computer (`--bucket` picks another).

### If you lose your catalog

At the end of every run that changed the catalog, `archive` saves a copy of it to the bucket under `_catalog/` (S3 Standard). The newest 10 copies are kept. `uv run icedepot snapshot` saves one at any time.

`uv run icedepot sync` keeps the catalogs of several computers level with the bucket. On a computer with no changes of its own, it downloads the newest catalog saved in the bucket, so a second computer sees the whole archive. On a computer with new archive runs, it sends its catalog to the bucket, and when both changed, it merges the two and keeps the old local catalog as `catalog-before-sync-<time>.sqlite`. `archive` syncs first, and the overview syncs once when it opens. It never touches a local file or an archived original.

`uv run icedepot rebuild-catalog` builds the catalog again from the bucket alone, for example on a new computer: it starts from the newest copy, adds every archive run listed under `_manifests/` that the copy does not hold yet, recovers files that are in `data/` but in no list from their own metadata, and marks files that are no longer in the bucket as missing (files deleted with `icedepot delete` are left out). It only reads the bucket. Before it replaces a catalog you already have, it asks, and keeps the old one as `catalog-before-rebuild-<time>.sqlite` next to it. `--from-manifests` ignores the copies; `--snapshot <key>` starts from a copy you choose.

### Checking the archive

`uv run icedepot audit` checks that the files in the bucket, your local catalog and the lists under `_manifests/` agree. It reports files recorded as archived that are gone from the bucket, files in the bucket the catalog does not know, files in no list, sizes, hashes, checksums or paths that differ, damaged lists, and missing thumbnails. Notes, such as uploads of a run that did not finish, do not count as problems. It only reads: nothing in the bucket or the catalog changes, and it exits with 1 when it finds a problem. `--check-objects` also reads each file's details in the bucket (one request per file, nothing is restored) to compare its stored SHA-256 and checksum. `--json` prints the report as JSON. The **Health** page has the same audit.

### Getting files back without IceDepot

Before the first upload, `archive` writes `README.txt` at the root of the bucket. It explains in plain words, for your family or a future you, what each folder holds and how to get a file back with the AWS console or the AWS command line, without IceDepot. A README you replaced with your own is left as it is.

### Using the archive from several computers

`icedepot.json` at the root of the bucket marks it as an IceDepot archive: the bucket layout version, and the generation number of the newest catalog copy (it goes up with each new copy). It also holds a lock, so only one computer changes the archive at a time: `archive` and `snapshot` take it before they write and give it back when they finish. If another computer holds it, they stop before uploading anything and say which computer and until when. A lock lasts 15 minutes and is renewed every 5 minutes while a run goes on, so a lock left by a run that stopped clears by itself. While another run holds it, the pages show **Archive locked** in the menu: press it to see which computer holds the lock, since when and until when, and to remove it sooner. `uv run icedepot unlock` does the same. Only remove it when IceDepot is not working on the other computer. A lock that was renewed since you looked is not removed.

Who can do what (your IceDepot user, the IceDepotUser and IceDepotAdmin roles, MFA, root) and how to look at your archive in the AWS console: [docs/aws-access.md](docs/aws-access.md).

To install the `icedepot` command from the repository instead, run `uv tool install <path-to-clone>` or `uv tool install git+https://github.com/lossingalex/icedepot.git`.

To work on IceDepot itself, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Limitations

On macOS, IceDepot makes thumbnails and previews of HEIC photos and videos with the system's own Quick Look, and preview clips with the system's `avconvert`, so there is no limitation.

On Windows and Linux:

- HEIC photos get no thumbnail for now. They are still archived and verified, with their capture date, size and camera.
- Videos get a poster, a thumbnail and a preview clip only if ffmpeg is installed. Without it, videos are still archived and verified, with their capture date, and the archive summary lists them.
- Preview clips also need an H.264 encoder in that ffmpeg (libx264, OpenH264, or the one built into Windows). The ffmpeg of the `video` extra and most system packages have one; IceDepot tries each in turn and lists the videos it could not make a clip of.

IceDepot does not include ffmpeg because the common ffmpeg builds, and the HEIC and H.265 (HEVC) codecs they contain, are licensed under the GPL, while IceDepot is Apache-2.0. You can decide to install ffmpeg yourself, in one of two ways:

- **With uv:** in your IceDepot folder, run `uv sync --extra video`. This adds the optional `imageio-ffmpeg` package, which brings its own ffmpeg.
- **System-wide:** install ffmpeg so that the `ffmpeg` command works in a terminal, for example `winget install ffmpeg` on Windows, or `sudo apt install ffmpeg` on Debian and Ubuntu (or your distribution's package manager). IceDepot uses the `ffmpeg` it finds on the PATH first.

IceDepot runs ffmpeg as a separate program, only to read a frame from your local video files and write a short preview clip into a temporary folder of its own.

On Windows, IceDepot opens files and folders whose full path is longer than 260 characters itself, even when Windows' long path setting is off. A file another program keeps open for itself (an email data file, a file being synced) is tried again for a few seconds, then listed as in use: close that program and archive the folder again.

On Linux and other systems, IceDepot cannot keep the computer awake during long runs yet, and says so when a run starts. Keep the computer awake yourself, or run the same command again if it went to sleep.

## Privacy

No telemetry, ever. IceDepot talks only to AWS endpoints in your own account, with your own short-lived credentials.

## How IceDepot is built

IceDepot is built with AI coding agents, using [OpenSpec](https://github.com/Fission-AI/OpenSpec) for spec-driven development ([specs](openspec/specs/)).

## Disclaimer

IceDepot is provided "as is", without warranty. Use it at your own risk and keep your own backups. See the [Apache License 2.0](LICENSE), sections 7 and 8.

IceDepot is an independent project, not affiliated with or endorsed by Amazon Web Services.

## License

[Apache License 2.0](LICENSE). See also [NOTICE](NOTICE).
