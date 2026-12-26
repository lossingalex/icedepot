# 4. Get files back

[Guide](README.md) · Before: [3. Look through your archive](browse.md) · Next: [5. Look after your archive](look-after.md)

Your files are frozen, so you ask for them first, wait, and then download them. This is called a *restore*. The archive itself does not change: you get a copy.

## 1. Fill the basket

In **Library** or **Folders**, tick the files you want and press **Add to restore basket**. In Folders you can tick whole folders too. You can also add everything a search found.

A basket holds up to 1,000 files. If you add more, the page says how many did not fit. Ask for the first ones, then add the same folders or the same search again: IceDepot leaves out what is already being restored or ready, and takes the rest. To ask again for such a file, tick the file itself.

## 2. Check the price and ask

Press **Restore** in the menu.

![The restore basket with four files, the number of days to keep the copy, and the two speeds with their price](images/basket.webp)

- **How long to keep the restored copy:** the number of days you have to download the files. 7 is a good choice. After that, the thawed copy disappears and you would pay to ask again.
- **How fast:** *Bulk* is the cheapest and takes up to 48 hours. *Standard* takes up to 12 hours and costs more.

Each button names its price. Press the one you want.

For a few photos the price is under one cent. For more, see [what it costs](questions.md#what-does-it-cost).

## 3. Wait

You can close IceDepot. AWS sends you an email when all the files of the basket are ready, if you confirmed the email subscription during the setup. If every file was already thawed when you asked, no email comes: the page shows them as ready.

The page of your request shows how far it is. **Check with S3 now** asks again.

## 4. Download

When the files are ready, the **Restore** page shows it at the top.

1. Press **Download**.
2. Choose the folder to save them in. IceDepot proposes a new folder in your Downloads. It can be anywhere in your home folder or on another drive.
3. Press **Download and verify**.

IceDepot checks that each file is exactly the one you archived. The files are saved in the folders you see in IceDepot.

It never replaces a file you already have. If another file has the same name, the new one gets "(restored)" in its name. If the download stops half way, start it again: it goes on where it stopped.

## Keep downloads free

Amazon gives you 100 GB of downloads a month for free. Above that you pay, and it is often the biggest part of the price: about $9 for each 100 GB, a little more in some regions.

Tick **Free-download mode** to stay within the free part. IceDepot then asks only for the files that fit this month and keeps the others in the basket for next month.

IceDepot counts only its own downloads on this computer. If you download from AWS in other ways too, less is left than it shows.

## Without IceDepot

Your files are not locked into IceDepot. Each one is a normal file in your own AWS account, with its name and folder. A text file called `README.txt` in your bucket explains, for your family or for you in ten years, how to get them back with only a web browser and the AWS account.

> [!TIP]
> Make sure someone you trust can find the sign-in details of your AWS account if you no longer can.

<details>
<summary><b>For technical users:</b> what happens behind</summary>

- A request sends one S3 `RestoreObject` per file, and writes the list of files to `_restores/` in the bucket. When the last file is ready, the function of the setup stack sends the email.
- The price counts the retrieval, the requests, the temporary copy in S3 Standard for the days you chose, and downloads above what is left of the free 100 GB.
- Each download is compared with the SHA-256 recorded when the file was archived. A damaged copy is reported and left for you to look at.
- On Windows, characters that Windows does not allow in names become `_`. The archive keeps the original names, and the page lists the changed ones.
- A file goes into the basket with the folder it is shown in at that moment. Moving it later does not change that basket.
- In a terminal: `icedepot restore add`, `show`, `request`, `status` and `download`. See [Commands](commands.md#restore). To download to a place the page does not accept, use `icedepot restore download --to FOLDER`.

</details>

[Guide](README.md) · Before: [3. Look through your archive](browse.md) · Next: [5. Look after your archive](look-after.md)
