# IceDepot user guide

IceDepot copies your photos, videos and files into your own storage space at Amazon, checks every copy, and lets you look through them at any time. It uses the cheapest storage Amazon has, called **Glacier Deep Archive**: about $1 to $2 a month for 1,000 GB in most regions.

The price is that cheap because the files are "frozen". You can always see small previews of them, but to get a full file back you ask for it first and wait up to two days. So IceDepot is for things you want to keep for years and rarely need: old photos, finished projects, scanned papers.

![The overview: how many files are archived, their size, the files of each year, what waits for you, and the health of the archive](images/overview.webp)

## Four things to know first

1. **IceDepot never deletes your files.** It reads them and copies them. When a copy is checked, it tells you the original is *safe to delete*. Deleting it, or keeping it, is up to you.
2. **You see the price first.** Nothing is uploaded or brought back before you press a button that shows what it costs.
3. **Getting files back takes time.** Up to 48 hours the cheap way, up to 12 hours the faster way.
4. **It is still new (pre-alpha).** Keep another copy of anything you cannot replace.

## The guide

Read the first two pages to begin. Come back for the others when you need them.

| Page | What you learn |
|---|---|
| [1. Get started](get-started.md) | Install IceDepot, set up your space at Amazon, sign in |
| [2. Archive your files](archive.md) | Choose a folder, check the price, upload, free up space |
| [Add photos from your phone](phone.md) | Send photos over your home Wi-Fi and archive them |
| [3. Look through your archive](browse.md) | Library, search, folders, sorting files, sharing a photo |
| [4. Get files back](restore.md) | Ask for files, wait, download them |
| [5. Look after your archive](look-after.md) | Health, several computers, updates, deleting from the archive |
| [6. Import from Apple Photos](apple-photos.md) | Mac only, uses the terminal |
| [7. Questions and problems](questions.md) | Costs, common messages and what to do |

For technical users:

| Page | What it covers |
|---|---|
| [Commands](commands.md) | Everything IceDepot does from a terminal |
| [How it works behind](how-it-works.md) | What is stored where, how files are verified, sync, locks and security |
| [Who can do what in AWS](../aws-access.md) | Users, roles, MFA and what the setup creates |

**Parts marked "For technical users" are closed at first.** You never need them to use IceDepot. Press one to open it.

<details>
<summary><b>For technical users:</b> what this looks like</summary>

These parts say what happens behind a page: the AWS features used, the files IceDepot keeps, and the matching commands.

</details>

## Help inside IceDepot

You do not have to read all this first. Each page of IceDepot has a **Help** button: below the menu, or at the top of a narrow window. It says in three steps what the page is for, and leads to the matching part of this guide.

![The Help panel beside the archive page: a small picture, three steps and a link to this guide](images/help.webp)

- **Getting started**, on the first page, takes you from the setup to your first archived folder. It ticks itself off. **Hide this list** takes it away.
- A small **?** next to a word tells you what the word means.
- **Guide**, at the bottom of the menu, brings you back here.

## Words used in this guide

| Word | What it means |
|---|---|
| **AWS** | Amazon Web Services, the part of Amazon that rents out storage. You have your own account there |
| **Bucket** | Your private storage space at AWS. IceDepot uses one |
| **Region** | The place in the world where your bucket is, such as Ireland or Sydney |
| **Archive** | All the files IceDepot has stored in your bucket |
| **Catalog** | IceDepot's list of what is in the archive. It is kept on your computer, with a copy in the bucket |
| **Preview** | A small version of a photo, or a few seconds of a video, that you can see at any time |
| **Restore** | Asking AWS to "thaw" a file so that it can be downloaded for a few days |
| **MFA** | A code from an app on your phone, asked besides your password |
