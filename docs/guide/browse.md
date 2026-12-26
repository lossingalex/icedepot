# 3. Look through your archive

[Guide](README.md) · Before: [2. Archive your files](archive.md) · Next: [4. Get files back](restore.md)

You can look through your archive at any time. It costs almost nothing and you do not have to wait, because the previews are not frozen.

There are two ways to look: **Library** shows everything by date, and **Folders** shows everything by folder.

## Library: everything by date

![The library with four photos ticked, and the bar to add them to the restore basket, move them or delete them](images/library.webp)

Files are grouped by the month the photo was taken. The years on the right take you further back.

**To find something,** type in the search box: a name, a folder, a year such as `2019`, or a camera. The first letters of a word are enough, and you can combine words: `samui 2019`.

Press **More filters and order** to choose dates, sizes, a camera or a folder, or to sort by size or name.

**To choose files,** tick them. **Select month** ticks a whole month. To tick a row of files, tick the first one, hold Shift and tick the last one. A bar then shows what you can do with them.

Some files carry a word:

- **Live:** a Live Photo, with its short video.
- **Restoring:** you asked for this file and it is on its way.
- **Ready:** you can download it now.

## See one file

![A photo shown large, with its date, camera, size and folder, and buttons to restore, share, move or delete it](images/viewer.webp)

Press a photo or video to see it large. Use the arrow keys, or swipe, to go to the next one. The panel on the side shows when it was taken, the camera, the size and the folder.

You see the *preview*, which is smaller than the original. A video plays its first seconds. To get the full file, press **Add to restore basket** and read [Get files back](restore.md).

A file without a preview, such as a Word document, shows an icon of its type.

## Folders: everything by folder

![The Folders page as a tree, with the folders on the left and what is in one folder on the right, sorted by name](images/folders.webp)

**Folders** shows the folders of your archive, as you archived them or sorted them since. The switch at the top changes how they look:

- **Thumbnails:** folders first, each with a picture of its files in it, then the files as large pictures. Press the title **Folders** or **Files** to close that part, and again to open it.
- **Tree:** all your folders on the left, and what is in one folder on the right, as in the Finder or Windows Explorer. Press **Name**, **Type**, **Date** or **Size** to sort the list, and press it again to turn the order round. Folders always come first.

IceDepot remembers which one you prefer, and the order of the list.

**To choose several things at once,** tick them: files, whole folders, or both. In Thumbnails, the box of a folder appears when you point at it. To tick a row, tick the first one, hold Shift and tick the last one. The bar at the bottom then works on all of them: add them to the restore basket, move them or delete them.

## Sort files into other folders

You can tidy your archive the way you like. In **Folders**, there are three ways to do it:

- **Drag** a file, a whole folder or everything you ticked onto another folder.
- **Tick files and folders** and press **Move to…**
- **Open a folder** and press **Move this folder**.

With the last two, a page shows all your folders. Choose one, or type the name of a new one, and press **Move here**.

**To make the folders first**, press **New folder**, write a name and press **Create**. The folder is made in the one you are looking at, and it can stay empty until you fill it. `Family/2026` makes a folder in a folder. To take an empty folder away, open it and press **Remove this folder**.

Changed your mind? Press **Undo**. For an older move, open the Move page of the file and press **Put back where archived from**.

> [!NOTE]
> Moving only changes where IceDepot *shows* a file. Nothing happens to the frozen file, and nothing moves on your computer. It costs nothing worth counting, and when you get files back they arrive in the folders you see here.

Three things that may surprise you:

- If the new folder already has a file with that name, the one you move gets a number, such as `IMG_1 (2).jpg`.
- Files you archive later appear in the folder you archive them into, even if you moved that folder in IceDepot.
- A folder you made stays when you move its last file away. A folder that came with your files goes with its last file.

If you use IceDepot on several computers, [update it on all of them](look-after.md#update-icedepot): an older version cannot show the moves and the new folders.

To remove a folder or files from the archive, see [Delete from the archive](look-after.md#delete-from-the-archive).

## See a folder in the AWS console

Open a folder and press **Open in S3**. A new tab shows the same folder in the AWS console, the website of Amazon where your archive is kept.

Sometimes the button first shows a short list. Moving a file in IceDepot does not move it in S3, so the files of one folder can be in another folder there, or in several. The list has a link to each one.

- **Sign in first.** The AWS console has its own sign-in: use your IceDepot user. If it says "Insufficient permissions", your AWS setup is older than this feature: [update it](look-after.md#update-your-aws-setup). Until then, choose your user name at the top right, then **Switch role**, and take the role `IceDepotUser`. [All the steps](../aws-access.md#look-at-your-archive-in-the-aws-console).
- **Only look.** Do not delete, rename or move anything there. IceDepot would not know, and would still list the files.

An empty folder has no such button: it exists only in IceDepot.

## Share a photo or a video

1. Open the file and press **Share**.
2. Choose **A preview**, which is smaller and works right away, or **The file itself**, which must be [restored](restore.md) first.
3. Choose how long the link works, from 1 to 12 hours, and press **Make the link**.
4. Press **Copy link** and send it.

Anyone who has the link can open that one file until the time is over. IceDepot does not keep the link, so copy it right away. Downloads through the link count toward your [free downloads](restore.md#keep-downloads-free).

<details>
<summary><b>For technical users:</b> what happens behind</summary>

- The pages read the catalog on this computer. Thumbnails and previews come from the bucket (S3 Standard, under `_thumbs/`) the first time and are then kept on this computer, so files seen before also open without a sign-in. They take [5 GB at most](look-after.md#choose-how-much-room-the-pictures-take), unless you choose another limit.
- Search matches the start of words in names, paths, dates, cameras and places, and ignores accents. `icedepot search` does the same in a terminal.
- A Live Photo is a photo and a video of 5 seconds or less, in the same folder and with the same name. Both are always restored, moved and deleted together.
- **A move** changes only the place recorded in the catalog. The object under `data/` keeps its name. Each move writes a small record under `_moves/` in the bucket, so the sorting survives a rebuilt catalog and reaches your other computers. In a terminal: `icedepot move`.
- **An empty folder** exists only in the catalog and in a record under `_moves/`. There is no object for it in the bucket. In a terminal: `icedepot new-folder` and `icedepot remove-folder`.
- An older version of IceDepot cannot read the current catalog. It cannot lose moves: the next sync of an updated computer reads the records again.
- **A share link** is a presigned S3 URL, made with a session that can read only that object. It ends earlier when the restored copy ends first; the page shows the real time. If your setup stack was made before share links existed, links last 1 hour until you [update the stack](look-after.md#update-your-aws-setup).

</details>

[Guide](README.md) · Before: [2. Archive your files](archive.md) · Next: [4. Get files back](restore.md)
