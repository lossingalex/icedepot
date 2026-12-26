# 5. Look after your archive

[Guide](README.md) · Before: [4. Get files back](restore.md) · Next: [6. Import from Apple Photos](apple-photos.md)

## The overview

The first page shows how much you have archived, what it costs each month, and what waits for you under **To do**: files ready to download, folders waiting for your answer, or an upload that ended early.

It works without a sign-in too, because the numbers are kept on your computer.

While your archive is new, it also shows **Getting started**: four steps from the setup to your first files back. See [Help inside IceDepot](README.md#help-inside-icedepot).

## Is all well?

The bottom of the menu says **Archive healthy**, or what needs a look. Press **Health** to see more:

- **Sign-in:** who is signed in, whether MFA is on, and how long your sign-in lasts.
- **Bucket:** checks that your space at AWS is private, encrypted and protected against mistakes. If one is not OK, the page says what to do.
- **Catalog:** the list of your archived files. **Sync now** brings it level with your other computers.
- **Audit:** compares the list with what is really in your bucket. Press **Run the audit** now and then, for example every few months. It changes nothing.

## Use several computers

Install IceDepot on the other computer and sign in with the same IceDepot user. Do **not** set up AWS again. The overview brings in the list of your archive by itself, and you see everything there too.

Keep IceDepot up to date on all of them.

Only one computer can change the archive at a time. If the menu says **Archive locked**, another computer is working. Wait until it is done.

If that computer was switched off in the middle, the lock goes away by itself after about 15 minutes. To remove it sooner, press **Archive locked**, make sure IceDepot is not working on the other computer, and press **Remove the lock**.

## Sign out

Do this when other people use the computer, or before you [give it away](#before-you-give-a-computer-away).

1. Press **Sign out** at the bottom of the menu, or on the **Health** page.
2. Read what changes, then press **Sign out**.

This removes the AWS sign-in from the computer. Your archive and your files stay as they are. If an upload is under way, IceDepot stops it first, and you can go on with it after you sign in again. If you can, let it end before you sign out. The delete of a folder stops too: delete the folder again to go on.

It also signs out other programs that use the same AWS profile. Links you shared keep working until their time is over.

<details>
<summary><b>For technical users:</b> what is removed, and what AWS still knows</summary>

IceDepot runs `aws logout` for the profile it uses and checks that the sign-in is gone. It then uses no key it still holds in memory. AWS itself is not told: a copy of the sign-in made earlier would work until its time is over. The **Sign out** page shows how an administrator ends it at AWS too, and so does [How to end a sign-in at AWS](../aws-access.md#how-to-end-a-sign-in-at-aws).

`aws logout` in a terminal removes the same sign-in, but an IceDepot that is running can go on for a little over an hour.

</details>

### Before you give a computer away

Signing out is not enough: the list of your files, with the places your photos were taken, and the previews IceDepot saved stay on the computer.

1. Let uploads end, then sign out as above.
2. Erase the whole computer, as its maker explains. That is the safest way, for IceDepot and for everything else on it.

<details>
<summary><b>For technical users:</b> if you do not erase it</summary>

- Run `aws logout --all` in a terminal. It removes every sign-in made with `aws login`, also of other AWS profiles. **Sign out** removes only the newest one of IceDepot's profile: if you once replaced somebody's sign-in, theirs is still there and still works.
- Close IceDepot and delete its app data folder. [How it works](how-it-works.md#on-your-computer) says where it is and what it holds.

</details>

## If your computer is lost or broken

Your archive is safe: it is at AWS, not on the computer.

1. [Install IceDepot](get-started.md#install-icedepot) on the new computer.
2. [Sign in](get-started.md#sign-in) with your IceDepot user, and choose the region of your archive.

The overview downloads the list of your files and all is back.

If the lost computer was still signed in, also [end that sign-in at AWS](../aws-access.md#how-to-end-a-sign-in-at-aws).

## Choose how much room the pictures take

The first time you look at a picture or a video, IceDepot downloads its preview and keeps a copy on your computer. Next time it opens at once.

These copies take **5 GB at most**. When that is full, the ones you looked at longest ago are removed from your computer, and downloaded again when you open them. Your own files and your archive are not touched.

To choose another limit, press **Settings** in the menu, type a number from 1 to 1,000 GB and press **Save**. In a narrow window, Settings is the small gear at the top. The limit is for this computer only.

## Delete from the archive

This removes archived copies **for good**. It cannot be undone, and files on your computer are not touched.

First choose what to delete:

- **A folder:** open it in Folders and press **Delete this folder**. Everything in it goes, with its subfolders. A folder that is empty has **Remove this folder** instead.
- **Several folders or files:** tick them in Folders, or files in the Library, and press **Delete…**
- **One file:** open it and press **Delete from the archive**.

Nothing is deleted yet. Then:

1. Read what will go, and whether there is a charge. Deleting itself is free or costs a few cents, but a file stored for less than 180 days is still billed for the days left.
2. Type `delete` and press the red button.

A large folder takes a while. The page shows how far it is, and you can press **Stop**. What is left stays in the folder, so you can delete the folder again to go on.

You need MFA, and a sign-in with your code in the last 24 hours. If yours is older, sign in again first. You can [choose a longer time](#choose-how-long-you-can-delete-after-a-sign-in).

> [!NOTE]
> **Was the same file found in several folders?** IceDepot stores it only once and shows it in one of them, but remembers the others. Deleting that folder does not delete the file: it then shows in the next folder. The archived copy goes when you delete it from its last folder. The page tells you which files go for good and which ones stay, and where.

If a folder you deleted is still on your computer and you archive it again, its files are archived again.

**Did the photos come from Apple Photos?** They stay in the album **IceDepot: archived** in Photos. Take them out of that album yourself: it would look as if they were still archived, and they would not be imported again. The delete page reminds you.

### Choose how long you can delete after a sign-in

In **Settings**, under **Signing in to delete**, choose 1, 3, 7, 14 or 30 days, or as long as you are signed in. AWS keeps your choice, and it counts on all your computers.

- To change it, sign in with your MFA code first, then save within 15 minutes.
- The longer the time, the longer somebody who gets hold of your computer or your sign-in can delete your archive too. 1 day is the safe choice.
- If Settings says that your AWS setup was made before there was a choice, [update your AWS setup](#update-your-aws-setup) once. Until then it is 12 hours.

## Update IceDepot

IceDepot is still changing often. To get the latest version:

1. Stop IceDepot with Ctrl+C. If it runs in the background, type `icedepot service uninstall`.
2. Type this in a terminal:

   ```sh
   uv tool install --reinstall https://github.com/lossingalex/icedepot/archive/refs/heads/main.zip
   ```

   If you added video previews or the Apple Photos import, use the longer line you installed it with, and put `--reinstall` after `install`.
3. Start it again, with `icedepot` or `icedepot service install`.

Update every computer that uses the archive. [The list of changes](../../CHANGELOG.md) says what is new.

## Update your AWS setup

If Health or Settings says that your setup needs to be updated, for example for **Archived originals cannot be replaced** or **Signing in to delete**:

1. On that page, download the setup template.
2. Sign in to the AWS console with your account email, choose the region of your archive, and open **CloudFormation**.
3. Choose the stack named `icedepot`, then **Update**, **Make a direct update**, **Replace existing template**, **Upload a template file**, and choose the file.
4. Keep every answer as it is. For the password, choose **Use existing value**. If your setup is older than 17 December 2026, there is a new question, **SignInDays**: 90 keeps you signed in for 90 days, 0 for 12 hours as before.
5. **Look at the user name before you go on.** It must still be the name you sign in to IceDepot with, `icedepot` unless you chose another.
6. Tick the box that says AWS may create IAM resources. On the last page, look at **UserName** once more: nothing can fill it in there, and it must say **Use existing value**, or your user name. Press **Submit**, and wait for **UPDATE_COMPLETE**.
7. Sign out of the AWS console. Otherwise AWS offers that sign-in to IceDepot, which refuses it.
8. Sign in again in IceDepot, as your IceDepot user and with your MFA code.

Your files are kept.

> [!WARNING]
> **Your browser or password manager can change the user name by itself.** AWS's form has a name and a password box, so it may put your email there, for example. With another name, AWS makes a new user and your old one stops working.

### If you cannot sign in after the update

If AWS refuses your password or your MFA code after the update, although both are right, the update probably changed the user name. Your archive is not touched, and you can put the name back. Do not give your old user a new password or a new MFA device: that does not help. AWS then says **Authentication failed: Invalid request**, or shows an error page with the number 400.

First check: sign in to the AWS console with your account email, open **CloudFormation** in the region of your archive, choose the stack named `icedepot`, and look at **UserName** in its **Parameters** tab. If that is the name you always used, the cause is another one: see [Locked out?](../aws-access.md#locked-out) If it is a different name:

1. Open **IAM**, then **Users**. If your old user is still in the list, open it. Its page says **Permissions policies (0)**, because the update took its permissions away. Delete it: AWS can only use its name again when it is gone.
2. Go back to the stack and choose **Update**, **Make a direct update**, **Use existing template**.
3. Type your old user name, and a new first password of at least 14 characters instead of **Use existing value**. Keep the other answers, and look at the name and the password again. Tick the box that says AWS may create IAM resources, press **Submit**, and wait for **UPDATE_COMPLETE**.
4. In **IAM**, **Users**, choose your user, then **Security credentials** and **Assign MFA device**. The code of the old user in your authenticator app does not work any more.
5. Copy the **SignInPage** address from the **Outputs** tab of the stack, sign out of the console, and open the address. Sign in with your user name and the first password, and choose a new password.
6. Sign in again in IceDepot, on every computer you use.

AWS removes the user with the wrong name. If it is still in the list of users, for example because you gave it MFA, delete it too. If you had chosen how long you can delete after a sign-in, choose it again in **Settings**: it is back to 1 day.

## Tell us what you think

**About IceDepot**, at the bottom of the menu, has the version, the conditions of use in plain words, and a link to send an idea or report a problem on GitHub.

<details>
<summary><b>For technical users:</b> what happens behind</summary>

- **Sync:** when only the bucket has a newer catalog, it is downloaded. When only this computer changed, its catalog is sent. When both changed, they are merged from the lists in the bucket, and the old local catalog is kept as `catalog-before-sync-<time>.sqlite`. In a terminal: `icedepot sync`.
- **Rebuild:** `icedepot rebuild-catalog` makes the catalog again from the bucket alone. It only reads the bucket.
- **The lock** is kept in `icedepot.json`, lasts 15 minutes and is renewed every 5 minutes while a run goes on. In a terminal: `icedepot unlock`.
- **The audit** is `icedepot audit` in a terminal. It exits with 1 when it finds a problem.
- **Deleting** goes through the `IceDepotAdmin` role. It removes every version of the file, then its previews, unless another archived file has the same content. It writes records under `_deletions/`, so another computer does not show the file as missing. When a delete stops part way, a file that may be gone is recorded as missing, never as archived, so it is not called safe to delete. The next sync looks again, and shows the files that are still there. In a terminal, `icedepot delete` takes several files, and `icedepot delete --place trips/Samui` a folder.
- **Deleting a folder** first syncs the catalog, so a place recorded by another computer counts. If the files are not the ones the page showed, or the bucket does not say, nothing is deleted. A file that somebody moves to another folder while the delete runs stays. Files go in groups of 100, with several requests at the same time; 1,000 files take about $0.02 of requests, as S3 does not charge for delete requests.
- **A file that stays** is shown at its other place with a record under `_moves/`, and the places taken out are listed in a record under `_deletions/`. So the result survives a rebuild. The path it was archived from stays recorded, and the local file there still counts as archived.
- **Several places:** `icedepot remove-path KEY PATH` does the same as **Remove this path** on the delete page of a file.

More: [How it works behind](how-it-works.md) and [Who can do what in AWS](../aws-access.md).

</details>

[Guide](README.md) · Before: [4. Get files back](restore.md) · Next: [6. Import from Apple Photos](apple-photos.md)
