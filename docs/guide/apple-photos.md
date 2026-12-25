# 6. Import from Apple Photos (Mac)

[Guide](README.md) · Before: [5. Look after your archive](look-after.md) · Next: [7. Questions and problems](questions.md)

The photos in the Photos app on a Mac are not in normal folders, so you cannot choose them on the Archive page. There is a separate import for them. It works only in the terminal, and only on a Mac.

Photos that are only on your phone can also come [over your home Wi-Fi](phone.md), but the iPhone leaves things out on that way. The import here keeps the originals.

> [!NOTE]
> This part is new and has had little testing with real photo libraries. Start with one small album.

**What it does:** it copies photos out of Photos, archives them, checks them, and puts them in an album called **IceDepot: archived**. It never deletes anything in Photos. When you are ready, you delete the photos of that album yourself.

> [!WARNING]
> Deleting a photo in the Photos app also deletes it from iCloud and from your iPhone and iPad.
>
> If you deleted imported photos **from the archive**, take them out of the album **IceDepot: archived** before you delete anything in it. IceDepot does not take them out by itself, and the import skips every photo of that album.

## Before the first time

Add the Photos part to IceDepot:

```sh
uv tool install --reinstall "icedepot[apple-photos] @ https://github.com/lossingalex/icedepot/archive/refs/heads/main.zip"
```

The first import asks for permission to use Photos. If it is refused, open **System Settings**, **Privacy & Security**, and allow your terminal app under **Full Disk Access** and **Automation**.

## Import an album

1. See your albums:

   ```sh
   icedepot photos albums
   ```

2. See what would happen, without changing anything:

   ```sh
   icedepot photos import --album "Holidays 2019" --dry-run
   ```

3. Import it. You see the price first and are asked before anything is uploaded:

   ```sh
   icedepot photos import --album "Holidays 2019"
   ```

Each time, it takes the oldest photos first, up to 5 GB. Run the same command again for the next ones, until nothing is left.

Instead of an album, you can choose by date:

```sh
icedepot photos import --older-than 5
icedepot photos import --from 2015-01-01 --to 2015-12-31
```

The first line takes everything older than 5 years.

## Good to know

- **Photos that are only in iCloud** are downloaded for the import. This takes time and some free space.
- **Live Photos** keep their short video. They count as archived only when both parts are.
- **Edited photos:** the original and your edits are kept. To also keep the edited picture as you see it, add `--edited`.
- **Bursts** with hidden pictures are left out, and stay in Photos.
- In your archive, the photos are in a folder called `apple-photos`, with folders by year and day.

<details>
<summary><b>For technical users:</b> what happens behind</summary>

- The import uses [osxphotos](https://github.com/RhetTbull/osxphotos), an optional extra for macOS. From a clone: `uv sync --extra apple-photos`, then `uv run --extra apple-photos icedepot photos import`.
- Each run exports to a new folder under `photos-staging` in the [app data folder](how-it-works.md#on-your-computer), as `YYYY/YYYY-MM-DD/<name>`: the original, an XMP file with the title, keywords, people and place, the video of a Live Photo, the RAW file of a RAW+JPEG pair, and an `.AAE` file with the edits.
- An item goes into the album only when every one of its files is verified. IceDepot reads the album back to be sure.
- At the end IceDepot removes the copies *it exported itself* in that run, once each is verified. `--keep-staging` keeps them. This is the only case where IceDepot removes a local file, and it never touches anything else.
- Other options: `--chunk-gb` (size of a run), `--staging FOLDER`, `--folder PATH` (another folder of the archive), `--yes`. Items that fail are tried again after the others.

</details>

[Guide](README.md) · Before: [5. Look after your archive](look-after.md) · Next: [7. Questions and problems](questions.md)
