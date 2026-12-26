# Who can do what in your AWS archive

This page is part of the [user guide](guide/README.md). It explains, in plain words, the sign-ins and roles that the IceDepot setup creates in your AWS account, what each one can do, and when you need MFA (multi-factor authentication: besides your password, a code from an app on your phone or a security key).

## The short version

| Who | What it can do | MFA needed? |
|---|---|---|
| **Your IceDepot user** (the IAM user the setup created, `icedepot` by default) | Very little on its own. It can sign in, see the names of the files in the bucket (not open them), change its own password, change its own MFA devices and choose how long it can delete after a sign-in (both only with a new MFA sign-in), and switch to the two roles below. | No, but turn it on (see below) |
| **IceDepotUser** (role) | Everyday work: upload files to the archive, browse it, restore files. It **cannot** delete archived files. | No |
| **IceDepotAdmin** (role) | Everything IceDepotUser can do, plus delete archived files and change the bucket's settings. | **Yes**, in the last 24 hours, or [as long as you chose](#how-long-you-can-delete-after-a-sign-in) |
| **Root** (your account email) | Everything in the account. Use it only to create the setup, and for emergencies. | Turn it on for root too |

## How IceDepot connects

1. You press **Sign in to AWS** in IceDepot and choose the region of your archive. IceDepot starts AWS's own command, `aws login`, and AWS's page opens in your browser: sign in there as your IceDepot user. IceDepot never sees what you type. If this computer is already signed in to AWS as someone else, IceDepot asks before it replaces that.

   You can also run `aws login` yourself in a terminal. If it asks for a region, give the region where you created the setup stack, which is where your bucket lives. You can see it in the AWS console at the top right, next to your account name, and at the end of your bucket name. Give its code, for example `ap-southeast-2` for Sydney or `us-east-1` for N. Virginia.

   In a terminal, the AWS CLI may ask after you sign in whether to set up AWS skills and an MCP server for AI coding agents. IceDepot does not need it: answer no. That setup would connect AI coding tools on your computer to this AWS sign-in, which can reach your archive. You can set it up later with `aws configure agent-toolkit` if you ever want it.

2. IceDepot reads that sign-in and **switches to IceDepotUser by itself**. You never switch roles by hand for everyday work, and IceDepot uses your sign-in's own rights only for the sign-in itself: to read how long it lasts and whether MFA is on, and to read and change [how long you can delete](#how-long-you-can-delete-after-a-sign-in).
3. Uploading, browsing and restoring all go through IceDepotUser. None of this needs MFA.

IceDepot never stores AWS keys or passwords. The sign-in lives in the AWS CLI's files on your computer. It renews itself every 15 minutes, for up to your IceDepot user's sign-in duration (90 days with the setup's default, below); after that, run `aws login` again.

## How long a sign-in lasts

Each IAM user has a **Sign-in duration** for `aws login`, from 1 hour to 90 days (12 hours unless it is changed). It does not change how long console sign-ins last.

The setup stack sets it for your IceDepot user: the **SignInDays** field of the stack form, 90 days by default. A small function in the stack does it, and it may change only this setting of your IceDepot user (your IceDepot user itself still cannot change it, so a stolen sign-in cannot make itself last longer). To change it, update your `icedepot` stack in CloudFormation (**Update**, **Use existing template**) with another number of days, and [check that your browser did not change the user name](guide/look-after.md#update-your-aws-setup); 0 clears it, so AWS's default of 12 hours applies again. The stack's **Outputs** tab shows the result in **SignInDuration**, and `icedepot status` and the **Health** page of IceDepot show how long your sign-in lasts. The new duration counts only for sign-ins made after the change, so run `aws login` again.

If your setup is older than this feature, or **SignInDuration** says "Not set", you can set it in the console instead: sign in as root (or another account administrator), open **IAM**, choose **Users**, then your IceDepot user. In the **Summary** section, choose **Edit**. For **Sign-in duration**, choose 90 days (or **Custom duration** and 90 days), then choose **Save changes**, and run `aws login` again. A value set this way stays until **SignInDays** changes.

Think about the trade-off before you choose 90 days:

- The sign-in is a file in your home folder (`~/.aws/login/cache/`). A copy of it on another computer may give the same access until it ends: everything IceDepotUser can do (see the table below), for up to 90 days, and deleting for as long as [you chose](#how-long-you-can-delete-after-a-sign-in) if you signed in with MFA. On a shared computer, or one you might lose, choose fewer days, or 0 for AWS's default of 12 hours.
- A copy of the sign-in can delete your archived files for good while AWS still lets it switch to IceDepotAdmin: for 1 day after your sign-in with MFA, or for the time you chose. It cannot replace archived files (`data/`) or manifests (`_manifests/`): the bucket refuses that for everyone. Also when it can no longer delete, it can save a new catalog snapshot and point `icedepot.json` at it, so your computers download a wrong catalog at their next sync, and it can replace thumbnails and previews (`_thumbs/`), so the library and preview share links show other pictures. It can also add new manifests, which a merge or a rebuild reads. A wrong catalog cannot make IceDepot delete another archived file: when you delete a file from the archive, IceDepot works out its thumbnail and preview keys from the file's content instead of taking them from the catalog, refuses any other recorded key (the delete plan names it), and checks that the object in the bucket has the content and size the catalog records before anything is deleted. A sync or rebuild also drops, and lists as a warning, any thumbnail record that is not at its standard key. A wrong catalog alone cannot make a file look safe to delete either: the report also checks each file's size and modified time on your computer. It can still make the catalog list files that are not archived, or leave some out. If you think this happened, rebuild the catalog from the manifests (`icedepot rebuild-catalog --from-manifests`), and run `icedepot audit` to compare it with the bucket.
- Deleting is protected apart from that: IceDepotAdmin needs a sign-in with MFA in the last 24 hours, however long the sign-in lasts, unless you [chose a longer time](#how-long-you-can-delete-after-a-sign-in).
- Changing the duration does not end sign-ins already made. If a computer with a sign-in is lost, [end the sign-in at AWS](#how-to-end-a-sign-in-at-aws).

## How to sign out

Press **Sign out** at the bottom of IceDepot's menu. IceDepot stops an upload under way, runs AWS's own command `aws logout` for its profile, and checks that the sign-in's file is gone from this computer. From then on it uses no key it still holds in memory. Other profiles stay signed in, unless they are signed in as the same user: AWS keeps one file for both, and the page names them first.

A program that already works with the sign-in, such as IceDepot in a terminal, can go on until its keys end: a little over an hour at most. Links you shared work until their own time is over.

The file of somebody who was signed in before, and was replaced, stays on the computer and still works. `aws logout --all` in a terminal removes every sign-in made with `aws login`, also those of other profiles.

### How to end a sign-in at AWS

`aws logout` does not tell AWS. The sign-in goes on there until its time is over, and a copy of the file made earlier would still work. If a computer is lost, or somebody may have copied the file, an administrator of the account ends it. Your IceDepot user is not allowed to.

1. Sign in to the AWS console as root (or another administrator), choose the region of your archive at the top right, and open **CloudShell** (the terminal icon in the bar at the top).
2. List the sign-ins of your IceDepot user, with your own account number and user name:

   ```
   aws signin list-sessions --status ACTIVE --principal-arn arn:aws:iam::123456789012:user/icedepot
   ```

   Your other computers are in the list too. `issuedAt` says when each one was made, in seconds since 1970: `date -d @1798041600` shows such a number as a date.
3. End the right one, with its `sessionArn`. If you are not sure which it is, end them all (up to five in one command, with a space between them) and sign in again on your other computers:

   ```
   aws signin batch-revoke-sessions --principal-arn arn:aws:iam::123456789012:user/icedepot --session-arns SESSION_ARN
   ```

It can take AWS up to one hour, and keys already given out work until they end. AWS's page on [sign-in session management](https://docs.aws.amazon.com/signin/latest/userguide/oauth-sign-in-session-management.html) says more.

## Why admin needs MFA

IceDepotAdmin can delete everything in the archive, including the older copies that versioning keeps. Your archive may hold your only copy of your photos, so a password alone is not enough to reach that role: AWS refuses the switch unless you signed in with MFA (a code from an authenticator app on your phone, or a security key) in the last 24 hours. With a 90-day sign-in, everyday work goes on for the whole 90 days, but before deleting or changing bucket settings you run `aws login` again with your MFA code.

### How long you can delete after a sign-in

You choose it in IceDepot, under **Settings**, **Signing in to delete**, or with `icedepot delete-sign-in`: 1 day (the default), 3, 7, 14 or 30 days, or as long as you are signed in. When the sign-in itself ends sooner, you sign in again then.

- **AWS enforces it.** The choice is a tag on your IceDepot user, `icedepot-delete-sign-in`, that the rules of IceDepotAdmin read. So it also holds outside IceDepot, and it counts on every computer you use. Without the tag, or with a value the rules do not know, it is 1 day.
- **A change needs a sign-in with your MFA code from the last 15 minutes**, to a longer or a shorter time. A copy older than that cannot give itself more time. One made in those 15 minutes can. If the AWS page offers a sign-in that is already open in your browser, sign out there first: only a new one asks for your code.
- **What a longer time costs.** Somebody who uses your computer, or who copied the sign-in's file, can delete your whole archive for good, older versions included, until the time you chose is over. Typing `delete` in IceDepot does not stop them, because they do not need IceDepot. With "as long as you are signed in" that is up to 90 days. **Sign out** removes the file from this computer; a copy goes on until you [end the sign-in at AWS](#how-to-end-a-sign-in-at-aws). To shorten the time for every sign-in at once, choose 1 day again.
- **A setup made before this choice** has a fixed limit of 12 hours. Settings says so, and gives the steps to [update your AWS setup](guide/look-after.md#update-your-aws-setup).

### Turn on MFA for your IceDepot user

Root adds the first MFA device. Your IceDepot user can change its own MFA devices only within 15 minutes of a sign-in with MFA, so it cannot add its first one itself. This is on purpose: otherwise anyone with a copy of your `aws login` sign-in could add an MFA device of their own and use it to reach IceDepotAdmin, or remove yours.

1. Sign in to the AWS console as root (your account email). During the setup you are already signed in as root.
2. Open **IAM**, choose **Users**, then your IceDepot user, then the **Security credentials** tab.
3. Choose **Assign MFA device** and follow the steps with an authenticator app on your phone.
4. Sign out of root and sign in as your IceDepot user, with your MFA code. Then run `aws login` again, so IceDepot gets a sign-in with MFA too.

Later, to add a second device or remove one, sign in to the console as your IceDepot user with your MFA code, choose your user name at the top right, then **Security credentials**, and do it within 15 minutes. After that, AWS refuses it until you sign in again.

If AWS refuses the switch to IceDepotAdmin, first check the account ID and the role name. If both are right, your current sign-in was usually made without MFA, or longer ago than [the time you chose](#how-long-you-can-delete-after-a-sign-in): sign out, sign in again with your MFA code, and try again (for IceDepot, run `aws login` again).

If you skip MFA, IceDepot still works for uploading, browsing and restoring. Only deleting and bucket settings are blocked.

To delete archived files, use IceDepot: open a file and choose **More**, **Delete from the archive**; open a folder in Folders and press **Delete this folder**; tick folders or files in Folders, or files in the Library, and press **Delete…**; or use `icedepot delete <key>` or `icedepot delete --place <folder>`. Each way, IceDepot switches to IceDepotAdmin for you, shows what will go and the early-deletion charge, asks you to type `delete`, then removes every version of each file, its thumbnails and its catalog records, and keeps a short record under `_deletions/`. Prefer it to the console, below, which IceDepot does not know about.

## What the setup creates, and why

The setup is one CloudFormation stack, `src/icedepot/aws/icedepot-setup.yaml`. This is everything it creates, what each part may and may not do, and the reason.

### The archive bucket

Named `icedepot-<account ID>-<region>`.

| Setting | What it does | Why |
|---|---|---|
| Block Public Access (all four switches on) | Nothing in the bucket can be made public, by a policy or an ACL. | Your photos are never on the open internet by mistake. |
| Encryption (SSE-S3) | AWS encrypts every file at rest. | Standard protection, at no extra cost. |
| Object ownership: bucket owner enforced | ACLs are switched off; your account owns every file. | Access is decided only by the IAM rules below. |
| Versioning on | Overwriting or deleting a file keeps the previous version. | A mistake or a bad upload can be undone. |
| Kept if the stack is deleted (`Retain`) | Deleting the stack removes the users, roles and alerts, but never the bucket. | Your archive cannot vanish with a setup clean-up. |
| A bucket policy that only refuses: no one may replace a file under `data/` or `_manifests/` | Any upload there must carry the condition "only if no file is at this name yet" (`If-None-Match`), so S3 refuses to replace an archived file, for every sign-in, admin and root included. Copying a file into `data/` is refused too. The policy gives nothing to anyone. | A file you archived can never be swapped for another one, even by a script or a mistake in the console. Versioning alone keeps a replaced original only 180 days. |

**Lifecycle rules** (automatic clean-up):

- Unfinished uploads are removed after 7 days, so you do not pay for broken pieces.
- Old versions of archived files (`data/`) are removed 180 days after they were replaced or deleted. That is your window to undo a mistake.
- Old versions of IceDepot's own small files (thumbnails, manifests, catalog, restore lists, `README.txt`, `icedepot.json`) are removed after 30 days.
- Leftover "delete markers" with nothing behind them are removed.

The stack does not move files between storage classes. When IceDepot uploads (from version 0.1), it sends your files straight to Glacier Deep Archive, and keeps thumbnails and previews in standard storage so you can browse without restoring.

### The restore email

- **Email topic (SNS)** with your address. AWS sends an email "AWS Notification - Subscription Confirmation" when the stack is created: you must click its "Confirm subscription" link, or no restore email arrives. IceDepot cannot do this step for you.
- **Restore function (Lambda, Python)**: when AWS finishes restoring a file under `data/`, it leaves a small "ready" mark for that file in each restore request ("basket") that holds it, under `_restores/<basket>/ready/`. When every file of a basket has its mark, it sends one summary email for the whole basket: how many files, their total size, until about when AWS keeps the restored copies, and the first few file names. IceDepot itself writes the marks of files that were already restored when you asked, because AWS sends no event for those. A basket whose files were all ready at once gets no email: IceDepot shows them as ready straight away.
- **Its permissions**: read and mark the restore lists under `_restores/`, and publish to the email topic. It **cannot** read, write or delete archived files under `data/`, and only S3 events from your own bucket can start it.
- **Cost**: a few S3 requests per restored file, about 1.5 US cents per 1,000 files, plus well under one cent of function run time.

### The cost alert

A monthly budget (default 5 US dollars) that emails you when the month's cost passes it, or is forecast to.

### Your IceDepot user (IAM user)

| Allowed | Not allowed |
|---|---|
| Sign in on AWS's page and with `aws login` (AWS's managed `SignInLocalDevelopmentAccess` policy) | Open, download, upload, restore or delete any file on its own |
| See the names of the buckets in your account, and the names, sizes and dates of the files in this one, so the S3 console shows them without switching role | See the contents of any other bucket |
| Choose how long it can delete after a sign-in, within 15 minutes of a sign-in with MFA | Any other tag, or a time that the rules do not list |
| Change its own password (AWS makes it change the first one) | Access keys: the setup creates none |
| Add, change and remove its own MFA devices, within 15 minutes of a sign-in with MFA (root adds the first one) | Change its MFA devices without a recent MFA sign-in, change other users, or MFA devices in use by them |
| Switch to IceDepotUser, and to IceDepotAdmin with MFA | Anything else in your account |

### The two roles

Both roles work only on this bucket, in your own account; the one exception is seeing the names of the account's buckets, which AWS cannot limit to one bucket. A role session lasts at most 1 hour and IceDepot renews it by itself.

| | IceDepotUser (everyday) | IceDepotAdmin (needs MFA) |
|---|---|---|
| See the names of the buckets in your account (for the S3 console's bucket list) | Yes | Yes |
| See the bucket, its contents and its safety settings | Yes | Yes, and all old versions |
| Upload files and restore them from Deep Archive | Yes | Yes |
| Replace an archived file under `data/`, or a run list under `_manifests/` | **No** (refused by the bucket policy) | **No** |
| Replace IceDepot's other files (`README.txt`, `icedepot.json`, thumbnails, catalog copies) | Yes | Yes |
| Delete IceDepot's catalog and restore lists | Yes | Yes |
| Delete archived files under `data/` | **No** (explicitly denied) | Yes |
| Permanently delete old versions | No | Yes |
| Change lifecycle, versioning, encryption or the restore event | No | Yes |
| Make the bucket public, change its access rules (including the bucket policy) or delete the bucket | No | **No** |
| Anything else outside this bucket | No | No |

### What only root can do

Root (your account email) is not limited by any of this. Deleting the bucket, making it public, changing IAM users and roles, or deleting the stack all need root or another account administrator. That is why root should be kept for emergencies, with its own MFA.

## Look at your archive in the AWS console

**As your IceDepot user (recommended):**

1. Sign in to the console as your IceDepot user. The sign-in address is in the setup stack's **Outputs** tab (`SignInPage`).
2. Open **S3**, then **General purpose buckets**, and choose your bucket, `icedepot-<account ID>-<region>`. You see its folders and files, with their sizes and dates. You see the names of the other buckets in your account too, but not their contents. Some columns or tabs, for example the bucket policy or the access status, may say "Insufficient permissions"; that is expected. If the list does not open, use the direct address instead: `https://s3.console.aws.amazon.com/s3/buckets/icedepot-<account ID>-<region>?region=<region>`. The exact bucket name is in the setup stack's **Outputs** tab (`BucketName`). **Open in S3** on the page of a folder in IceDepot leads straight to that folder.

This is to look only: opening, downloading or uploading a file is refused. If the bucket says "Insufficient permissions to list objects", your setup is older than this: [update it](guide/look-after.md#update-your-aws-setup), or switch role as below.

**To do more in the console,** switch to a role:

1. Choose your user name at the top right, then **Switch role**.
2. Enter your 12-digit account ID (shown in the menu under your user name, and in the bucket name) and the exact role name: `IceDepotUser` to open a small file such as `README.txt`, or `IceDepotAdmin` to delete (needs MFA, see above).
3. To go back, choose your user name, then **Switch back**.

With IceDepotUser in the console too, only look. Do not upload, rename or delete anything: the role can delete IceDepot's own records under `_catalog/` and `_restores/` and replace its other files, and IceDepot would not know. The console's plain upload is refused under `data/`, because it does not ask for "only if no file is there yet".

**As root, if you really need to:** root can do everything, without switching roles. Keep it for the setup and emergencies, protect it with its own MFA, and keep its password somewhere safe and offline. Root cannot switch to the IceDepot roles, and IceDepot refuses to work with a root sign-in.

## Deleting in the console

- **IceDepot is not told.** Its records still list the file, and a catalog rebuild shows it as missing. `icedepot delete` avoids this.
- **A plain Delete only hides the file.** The bucket keeps older versions, so the file can be brought back: turn on **Show versions** (only IceDepotAdmin sees them) and delete the "delete marker". After 180 days a lifecycle rule removes the hidden version for good.
- **Deleting a file's version (not its delete marker) with Show versions on cannot be undone.** It removes that version at once and for good; the console asks you to type "permanently delete" first. Only do this if you are sure.
- **It does not save money right away.** Deep Archive bills every file for at least 180 days, even if you delete it sooner.

## Locked out?

- **It stopped when you updated the setup stack:** the update probably changed the user name, and a new password or MFA device does not help. See [If you cannot sign in after the update](guide/look-after.md#if-you-cannot-sign-in-after-the-update).
- **Forgot your IceDepot user's password, or lost your phone with the MFA app:** sign in as root, open **IAM**, then **Users** and your IceDepot user. Under **Security credentials** you can set a new console password or remove the MFA device, then assign a new one. Your IceDepot user cannot do this itself without a working MFA device.
- **Lost access to root:** use AWS's "Forgot password" link on the root sign-in page, or contact AWS Support. This is why root's password and MFA should be kept safe and offline.

## Other sign-ins

Other ways to sign in, such as IAM Identity Center (`aws sso login`), may work for everyday use, but they are not supported, and they never reach IceDepotAdmin. Use your IceDepot user with `aws login`.
