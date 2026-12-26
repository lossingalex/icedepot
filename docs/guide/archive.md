# 2. Archive your files

[Guide](README.md) · Before: [1. Get started](get-started.md) · Next: [3. Look through your archive](browse.md)

Press **Archive** in the menu. You go through four steps: Choose, Review, Upload and Clean up.

## Step 1: Choose

![The first step, with the buttons to choose a folder or files](images/choose.webp)

Choose a folder, with everything in it, or just some files:

- **On a Mac:** drag it from the Finder onto the page, or press **Choose in Finder** or **Choose files in Finder**.
- **On Windows:** press **Choose a folder** or **Choose files**.
- **On any computer:** press **Browse here** to look through your folders and drives in IceDepot, or type the path. On Linux the button is called **Browse folders and files**.

### Where the files go

The first field, **On your computer**, is what you archive. The second one, **Save it in this IceDepot folder**, says in which folder of your archive the files will be. You can leave it empty: your files then go into a folder with the same name as on your computer.

Type a folder to put them in another place. As you type, IceDepot shows the folders you already have whose name fits. Pick one, or keep your own words to make a new folder. A slash makes a folder in a folder: `photo/mobile` is the folder *mobile* in the folder *photo*.

After the slash comes the name of the folder on your computer. It is ticked at first, so your files get a subfolder of their own. Untick it to put them straight into the folder you typed: the name is then crossed out. The line below always shows the result.

![The two fields: the folder on the computer, and the IceDepot folder with the name of the first one after a slash. The line below says where the files will be saved](images/where.webp)

For a folder called *2016* on your computer:

| You type | Name ticked | The files are saved in |
|---|---|---|
| nothing | yes | `2016` |
| `photo` | yes | `photo/2016` |
| `photo` | no | `photo` |
| `photo/mobile` | yes | `photo/mobile/2016` |

The next time you choose the same folder, IceDepot fills in where it went last time.

Good to know:

- Capital letters count: *Photo* and *photo* are two folders. IceDepot tells you when you are about to make a second one.
- When another file already has the same name in that folder, the new one gets a number, such as `IMG_1 (2).jpg`. The review tells you. Nothing is replaced.
- Files that are already in your archive are not uploaded a second time, and stay in the folder where they are. To see them in another folder, [move them](browse.md#sort-files-into-other-folders). That is free.

### Previews

Press the line that starts with **Previews** to change them. Most people can leave them as they are. IceDepot makes a small version of each photo and PDF, and a clip of the first seconds of each video. That is how you can look at your files later without paying to get them back. You can make them larger, or turn them off.

Then press **Review what will be archived**.

**Photos on your phone?** You can [send them over your home Wi-Fi](phone.md).

**Adding new files later?** Folders you archived before are listed on the same page, under **Archived before**. Choose one again: only the new files are uploaded.

### Your list

The folder goes to **Your list**. You can add the next folder right away, without waiting. IceDepot reads up to four folders at the same time and shows how far each one is.

**Remove** only takes a folder off this list. Your files stay where they are, on your computer and in the archive.

## Step 2: Review

IceDepot reads every file, which can take a while for a big folder. Then you see what would happen. Nothing has been uploaded yet.

![The review: what will be uploaded, what is archived already, copies, and the price](images/review.webp)

- **To upload:** new files.
- **Already archived:** files that are in your archive. They are not uploaded again.
- **Copies, stored once:** the same photo in several places is stored one time, so you pay for it once.
- **What it costs:** the upload, paid once, and the storage, paid each month.
- **Skipped** and **Ignored:** things IceDepot leaves out, with the reason. See [what is left out](#what-is-left-out).

> [!IMPORTANT]
> Amazon charges each file for at least 180 days, even if you delete it sooner. The review shows this as **Least storage charge**.

If all looks right, press the **Upload** button. It names the price. In **Your list**, the button **Archive for** and the price does the same.

## Step 3: Upload

You see how much is sent and about how long is left.

- **Pause** stops for a while. **Resume** carries on.
- **Stop after this file** ends the upload. What is done stays done. **Go on with this folder** continues later.
- **Upload speed limit** keeps some of your internet line free for others. 10 Mbit/s is a good start.

You can close the browser page, but keep IceDepot running and the computer on. IceDepot keeps a Mac or a Windows PC from going to sleep by itself. Closing the lid of a laptop can still put it to sleep. On Linux, turn off sleep yourself for a long upload.

If you agreed to several folders, they are uploaded one after the other. When you stop one, the others wait until you press **Go on with the others**.

If something stops the upload, such as a lost connection, start it again. Files already archived are not sent twice.

## Step 4: Clean up

![The last step: which files are safe to delete, a note to keep, and a button to show the folder](images/cleanup.webp)

IceDepot tells you how many files are **safe to delete**. That means the file is in the archive, the copy was checked, and the file on your computer has not changed since.

1. Press **Download the note**. It is a text file that lists where each file went and how to get it back. Keep it.
2. Press **Show in Finder** (on Windows, **Show in File Explorer**) and delete the files yourself, if you want the space.

IceDepot checks again each time you open this page. It also looks at the archive, so files you deleted from another computer count. If it cannot reach the archive, it says how old its list is: then try again later before you delete anything.

**Open it again just before you delete**, and keep the files listed under **Not safe to delete: keep these**.

> [!WARNING]
> Once you delete a file from your computer, the archive may hold your only copy. For photos you could never replace, keep a second copy somewhere, for example on an external disk.

## Folders in iCloud Drive, Google Drive or OneDrive

These folders often hold files that are only online, not on your computer. IceDepot downloads each one to read it, so this needs time and free space. It downloads several at once.

- Big folders are slow, because every file is downloaded first. If nothing moves for an hour, press **Stop**, then **Go on**. What was read already is kept.
- **Google Docs, Sheets and Slides are left out.** On your computer they are only links. Download them from Google as Word, Excel or PDF first.
- **If the folder is bigger than your free space,** the page says so. IceDepot can archive it a few GB at a time, but only from the terminal. See the technical part below.

<details>
<summary><b>For technical users:</b> archive a folder larger than the free disk space</summary>

```sh
icedepot archive ~/path/to/folder --chunked
```

It downloads, archives and verifies at most 5 GB at a time (`--chunk-size 20` for 20 GB). When the next part does not fit, it waits and lists the files that are safe to delete. Free some space (delete those files and empty the Trash, or use **Remove Download** in the Finder) and it carries on by itself. Ctrl+C stops it; the same command carries on later without downloading archived files again. `--dry-run` shows the parts and the highest possible price.

</details>

## Let it run in the background

Normally IceDepot stops when you close the terminal window. On a Mac or a Windows PC, it can start by itself each time you sign in, so long uploads go on. Type this once in a terminal:

```sh
icedepot service install
```

From then on, open IceDepot with `icedepot service open`. To undo it: `icedepot service uninstall`.

## What is left out

- System files that you do not need, such as `.DS_Store` and `Thumbs.db`, and temporary files.
- Shortcuts and links to other folders.
- Google Docs, Sheets and Slides, as said above.
- Apple Photos libraries. Use the [Apple Photos import](apple-photos.md) instead.
- Files that cannot be read, for example because another program has them open. Close that program and archive the folder again.
- The files you chose to leave out yourself.

The review lists all of them, so you always know.

### Choose files to leave out

Open **Settings** and go to **Files to leave out of the archive**. You can leave out files:

- **by name.** `*.bak` is every file that ends in .bak, and `draft*` every file that starts with draft.
- **by type,** such as videos or music.
- **by size,** such as everything larger than 4 GB.

This counts for every folder you archive from then on. IceDepot does not read or upload these files, and you do not pay for them. They stay on your computer, and IceDepot does not call them, or a folder that holds one, safe to delete.

What is in the archive already stays there. If you choose single files to archive, they are archived even when a rule would leave them out. The moving part of a Live Photo is a video, so leaving out videos leaves it out too.

<details>
<summary><b>For technical users:</b> what happens behind</summary>

- **Reading** computes the SHA-256 of each file. It is compared with the catalog, so a file is recognised by its content, whatever its name.
- **Before an upload** IceDepot looks at the folder again. If anything changed since the review, it uploads nothing and shows the new numbers.
- **Each upload** carries a checksum that S3 checks on arrival. IceDepot then compares the size, checksum and SHA-256 that S3 reports with the file. If a file changed since it was read, nothing is stored.
- **The folder in the archive** is the start of the key: `photo/2016` gives `data/photo/2016/…`. The first name is what the catalog calls the collection, the word earlier versions used on these pages.
- **Nothing is overwritten.** A different file with a taken name gets ` (2)` in its name, and the bucket itself refuses to replace an archived file.
- **Online-only files** are read about 8 at a time in all, shared between the folders. The first folder of the list gets the free disk space first.
- **A pause** starts after the current file, or the current 64 MiB part of a large one. A large file paused for more than 7 days is sent again. The speed limit covers the originals, not the small previews, and ends when IceDepot stops.
- **The list** is saved on this computer only (`reviews.sqlite`). After a restart it comes back, but uploads must be agreed to again.
- **The service** is a LaunchAgent on macOS and a scheduled task of your own on Windows. See [Commands](commands.md#background-service).
- The same steps in a terminal: `icedepot scan`, `icedepot archive` and `icedepot report`. See [Commands](commands.md#archive).

</details>

[Guide](README.md) · Before: [1. Get started](get-started.md) · Next: [3. Look through your archive](browse.md)
