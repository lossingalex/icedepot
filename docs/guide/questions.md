# 7. Questions and problems

[Guide](README.md) · Before: [6. Import from Apple Photos](apple-photos.md)

## What does it cost?

IceDepot is free. You pay Amazon for the storage, on your own AWS bill. Some examples, for photos of 5 MB each:

| | US East (N. Virginia) | Sydney |
|---|---|---|
| **Archive 100 GB** (20,000 photos), once | $1.21 | $1.43 |
| Keep them, each month | $0.18 | $0.29 |
| **Archive 1,000 GB** (200,000 photos), once | $12.08 | $14.29 |
| Keep them, each month | $1.75 | $2.83 |
| **Get 10 GB back**, once | $0.13 | $0.17 |
| **Get 100 GB back**, once | $1.30 | $1.70 |
| **Get 500 GB back** in one month, once | $42.48 | $54.07 |

IceDepot worked these out with Amazon's prices of 17 December 2026, without taxes, with previews on. Getting files back is the slow, cheap way (Bulk), kept for 7 days. Large files such as videos cost less per GB to upload than small ones. The last line is high because only the first 100 GB of downloads each month are free. IceDepot always shows the price for your own files before you agree.

IceDepot knows the prices of six regions: N. Virginia, Oregon, Ireland, Frankfurt, Singapore and Sydney. Elsewhere it works too, but shows no amounts.

## Can I delete the photos on my computer afterwards?

Yes, if IceDepot says they are **safe to delete**. Remember that the archive may then be your only copy. For what you could never replace, keep another one.

## Can I stop in the middle?

Yes, at any time. Files that are done stay done, and IceDepot goes on with the rest later.

## Is it private?

Your files are in your own AWS account, encrypted by AWS, and not open to the internet. IceDepot has no server of its own and sends nothing to its makers.

AWS holds the key to that encryption, as with most online storage. If a file must be unreadable even for AWS, encrypt it yourself before you archive it.

## What if IceDepot stops existing?

Your files stay in your account as normal files, and `README.txt` in your bucket says how to [get them back without IceDepot](restore.md#without-icedepot).

## Can I use it on my phone?

To add photos and to look at your archive, yes, while IceDepot runs on your computer and both are on your home Wi-Fi. See [Add photos from your phone](phone.md). For everything else you need the computer. There is no app for phones.

## Something is not working

| What you see | What to do |
|---|---|
| `icedepot` is not found in the terminal | Close the terminal and open it again. If that does not help, type `uv tool update-shell` and open it once more |
| **This IceDepot session is not open in this browser tab** | The address stays the same, but each start needs its own link once. Use the page that opened when you last started IceDepot. If it runs in the background, type `icedepot service open` |
| The browser cannot find `icedepot.localhost` | Write `127.0.0.1` in its place in the address. Safari knows the name from macOS 26 on |
| **Not signed in** | Press **Sign in to AWS**. Your sign-in lasts up to 90 days |
| AWS refuses your password or your code since you updated the AWS setup | The update probably changed your user name. [How to put it back](look-after.md#if-you-cannot-sign-in-after-the-update) |
| You want to sign out | Press **Sign out** at the bottom of the menu. [What it does](look-after.md#sign-out) |
| You are signed in as the root user | You used your account email. Sign in with your everyday IceDepot user instead |
| AWS cannot be reached | Check your internet connection. You can still look at the library |
| IceDepot looks in the wrong region | Press **Sign in to AWS** again and choose the region of your archive |
| **Archive locked** | Another computer is working on the archive. See [Use several computers](look-after.md#use-several-computers) |
| The folder does not fit on the disk | Its files are online only and need more free space. Free some space, or [archive it in parts](archive.md#folders-in-icloud-drive-google-drive-or-onedrive) |
| The folder changed since the review | Look at the new numbers and press the upload button again |
| A file is in use by another program (Windows) | Close that program, then archive the folder again |
| Photos or videos show an icon and no picture | On Windows and Linux, photos in the HEIC format of the iPhone get no preview, and videos need ffmpeg. The files themselves are archived and safe. See [Install IceDepot](get-started.md#install-icedepot) |
| No email when files are ready | Open the email "AWS Notification - Subscription Confirmation" and confirm it. Look in your spam folder too |
| Deleting is refused | Turn on MFA, then sign in again with your code. See [Delete from the archive](look-after.md#delete-from-the-archive) |

Anything else? Look at the terminal window where IceDepot runs: it has the details. Then [tell us on GitHub](https://github.com/lossingalex/icedepot/issues). Everyone can read what you write there, so leave out file names, bucket names and your AWS account number.

<details>
<summary><b>For technical users:</b> where to look further</summary>

- `icedepot status` checks the sign-in and the bucket. `icedepot audit` checks the archive.
- In the background, messages go to `logs/server.log` in the [app data folder](how-it-works.md#on-your-computer).
- If the archive is in another region than the one IceDepot uses: `icedepot setup aws --region <region>`.
- If the catalog is damaged: `icedepot rebuild-catalog`.
- Locked out of AWS: see [Locked out?](../aws-access.md#locked-out)

</details>

[Guide](README.md) · Before: [6. Import from Apple Photos](apple-photos.md)
