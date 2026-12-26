# Commands

[Guide](README.md) · **This page is for technical users.** Most of it can also be done on the pages of IceDepot.

`icedepot COMMAND --help` lists every option. From a clone, write `uv run icedepot` instead of `icedepot`.

A *key* is the name of a file in the bucket, such as `data/trips/Samui/IMG_1.jpg`. `icedepot search --json` prints keys.

## Start and status

| Command | What it does |
|---|---|
| `icedepot` or `icedepot serve` | Start the local pages. `--no-browser` only prints the link, `--port N` picks another port than 4233 (0: a random free one) |
| `icedepot status` | What is archived, who is signed in, and the bucket checks. Exits with 1 on a problem |
| `icedepot setup aws` | Save the setup template and print the setup steps. `--region` saves the region of your archive |
| `icedepot settings` | The room the saved previews take, and their limit. `--preview-limit 10` sets it to 10 GB (from 1 to 1,000). Also the [files to leave out](#archive) |
| `icedepot delete-sign-in` | How long you can delete after a sign-in with MFA. `icedepot delete-sign-in 7` makes it 7 days (1, 3, 7, 14, 30, or `session`: as long as you are signed in), within 15 minutes of a sign-in with your MFA code |
| `icedepot --version` | The installed version |

## Archive

```sh
icedepot scan ~/Pictures/2019                 # list what would be archived; reads names only
icedepot archive ~/Pictures/2019 --dry-run    # read the files, show the plan and the price
icedepot archive ~/Pictures/2019              # the same, then ask, upload and verify
icedepot archive IMG_1.jpg IMG_2.jpg          # only these files of one folder
icedepot archive ~/Pictures/2019 --folder photo   # save in photo/2019
icedepot report ~/Pictures/2019               # what is safe to delete, now
```

Useful options of `archive`:

| Option | What it does |
|---|---|
| `--folder photo/mobile` | The folder of the archive to save in. The name of your folder is added at its end. Default: where it went last time, or a folder of its own name |
| `--no-keep-name` | Do not add the name of your folder to `--folder` |
| `--ignore '*.bak'` | Leave out the files with this name too, for this run. Can be repeated |
| `--yes` | Do not ask before the upload |
| `--note FILE` | Save the "where did my files go" note. Never replaces a file |
| `--no-previews`, `--preview-size 1024` | No photo and PDF previews, or larger ones (default 512 px) |
| `--no-clips`, `--clip-length 10` | No video clips, or longer ones (default 5 seconds) |
| `--speed-limit 10` | At most 10 Mbit/s. In a terminal, Enter pauses and resumes |
| `--chunked`, `--chunk-size 20` | For folders larger than the free disk space, a few GB at a time (default 5). Only in a terminal |

`scan --hash` also reads every file and lists copies inside the folder. `report` takes `--folder` and `--no-keep-name` as `archive` does. It syncs the catalog first when you are signed in; `--offline` skips that. A file whose modified time changed is reported as changed: archive the folder again, and it is checked by its content.

To leave files out of every run, use `icedepot settings`. The options can be combined and repeated:

```sh
icedepot settings --leave-out '*.bak' --leave-out-type video   # by name, by type
icedepot settings --larger-than 4GB --smaller-than 10KB        # by size; 'none' for no limit
icedepot settings --keep '*.bak' --keep-type video             # take them back
```

The types are `photo`, `video`, `audio`, `pdf`, `document`, `spreadsheet`, `presentation`, `text`, `archive` (compressed files) and `unknown` (every other type). `scan`, `archive` and `report` follow these rules for a folder, not for files you name one by one.

If the computer went to sleep or the connection was lost, run the same command again.

## Find and look

```sh
icedepot search samui 2019 mp4
icedepot search --type photo --from 2019-01-01 --to 2019-12-31 --camera iphone
icedepot search --min-size 1GB --sort largest --json
icedepot folders "Family photos/Koh Samui 2019"
icedepot folders "Family photos/Koh Samui 2019" --s3   # where its files are in S3, with links
icedepot timeline 2019-07
icedepot preview data/2019/clip.mp4 --output clip-preview.mp4
```

These read the catalog on this computer and need no sign-in, except `preview`, which fetches a preview it does not have yet.

## Move

```sh
icedepot move trips/Samui phone/IMG_1.jpg --to Family/2019
icedepot move Family/2019/Samui --to /        # to the top
icedepot move Family/2019/Samui --back        # where it was archived from
icedepot new-folder Family/2026               # an empty folder, to sort files into
icedepot remove-folder Family/2026            # only while no file is in it
```

Name files and folders as `icedepot folders` shows them.

## Restore

```sh
icedepot restore add data/2019/IMG_1.jpg      # or --folder, --month 2019-07, --search "samui"
icedepot restore show --tier Standard --days 3
icedepot restore request                      # shows the price and asks
icedepot restore status
icedepot restore download --to ~/Desktop/back
```

`restore remove` and `restore clear` take files out of the basket. `restore list` shows earlier requests. `--free-only`, for `request` and `download`, stays within the free 100 GB of the month.

## Share

```sh
icedepot share "data/2019/IMG_1.jpg" --hours 6      # the file, once restored
icedepot share "data/2019/clip.mp4" --preview       # its preview, no restore needed
```

## Delete from the archive

```sh
icedepot delete --place trips/Samui           # a folder, as `icedepot folders` shows it
icedepot delete data/2019/IMG_1.jpg data/2019/IMG_2.jpg
icedepot remove-path data/2019/IMG_1.jpg phone/IMG_1.jpg
```

`delete` shows what goes and the early-deletion charge, then asks you to type `delete`. No option skips the question. It needs a sign-in with MFA in the last 24 hours, or [as long as you chose](#start-and-status). With `--place` (a folder or a file, given as many times as you like), a file that is in another folder too stays in the archive and is shown there. When every file stays, a yes is enough and MFA is not needed. With keys, a file goes with all its places. `remove-path` only takes one of several recorded places out of the records.

## Keep the catalog in order

| Command | What it does |
|---|---|
| `icedepot sync` | Bring this computer's catalog and the bucket's level |
| `icedepot snapshot` | Save a copy of the catalog to the bucket now. Archive runs do this by themselves. Only in a terminal |
| `icedepot rebuild-catalog` | Make the catalog again from the bucket. `--from-manifests` ignores the saved copies, `--snapshot KEY` starts from one you choose. The old catalog is kept beside the new one. Only in a terminal |
| `icedepot audit` | Compare bucket, catalog and lists. `--check-objects` also reads the details of each file, `--json` prints JSON. Exits with 1 on a problem |
| `icedepot unlock` | Remove a lock left behind |

## Background service

`icedepot service install`, `open`, `status` and `uninstall`, on macOS and Windows.

- **macOS:** one LaunchAgent, `~/Library/LaunchAgents/icedepot.server.plist`.
- **Windows:** one scheduled task of your own, `IceDepot Server`. `uninstall` leaves its task file `icedepot-task.xml` in the app data folder.
- **Linux:** not available. Keep `icedepot serve` running in a terminal.

Run `service install` again after you update or reinstall IceDepot. If you run it with `uvx`, also after `uv cache clean`, which removes the Python the service uses. When the service is stopped during an upload, it ends the file under way (a very large one is cut short after a minute) and gives the archive lock back. Uploads started with `icedepot archive` in a terminal still stop with that terminal.

## Apple Photos

`icedepot photos albums` and `icedepot photos import`, on macOS. See [Import from Apple Photos](apple-photos.md).
