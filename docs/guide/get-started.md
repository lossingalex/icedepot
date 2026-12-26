# 1. Get started

[Guide](README.md) · Next: [2. Archive your files](archive.md)

You do this once. It has three parts: install IceDepot, set up your space at AWS, and sign in. Allow about 30 minutes. The first part uses the terminal for a moment; after that, IceDepot is a page in your browser.

## Install IceDepot

You need a Mac, a Windows PC or a Linux computer.

1. **Open a terminal.** On a Mac, open the app called *Terminal*. On Windows, open *PowerShell* from the Start menu.
2. **Install uv**, the small free program that installs IceDepot. Copy the line for your computer, paste it in the terminal and press Enter:

   Mac or Linux:

   ```sh
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Windows:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

3. **Close the terminal and open it again.** Then install IceDepot:

   ```sh
   uv tool install https://github.com/lossingalex/icedepot/archive/refs/heads/main.zip
   ```

4. **Start it:**

   ```sh
   icedepot
   ```

IceDepot opens in your browser. Keep the terminal window open while you use it. To stop IceDepot, press Ctrl+C in that window.

Next time, open a terminal and type `icedepot` again. On a Mac or a Windows PC you can also [let it run in the background](archive.md#let-it-run-in-the-background).

**On Windows and Linux,** videos get previews only when a free program called ffmpeg is there. To add it, use this line in step 3 instead:

```sh
uv tool install "icedepot[video] @ https://github.com/lossingalex/icedepot/archive/refs/heads/main.zip"
```

<details>
<summary><b>For technical users:</b> other ways to install</summary>

- uv also installs the Python that IceDepot needs (3.11.5 or newer). `brew install uv` and `winget install --id=astral-sh.uv -e` work too. If `icedepot` is not found, run `uv tool update-shell` and open a new terminal.
- The install line above takes the latest code of the `main` branch. IceDepot is not on PyPI yet; once it is, `uvx icedepot` will run it.
- From a clone: `git clone https://github.com/lossingalex/icedepot.git`, then `uv sync` and `uv run icedepot`. Put `uv run` before every `icedepot` command of this guide. `uv sync --extra video` adds ffmpeg.
- A system-wide ffmpeg works as well (`winget install ffmpeg`, `sudo apt install ffmpeg`) and is used first. See [Limitations](../../README.md#limitations).
- IceDepot listens on this computer only (127.0.0.1 and ::1), on port 4233, which spells ICED on the keys of a phone. When another program has that port, it takes a random free one. `--port` picks another.
- The address is `http://icedepot.localhost:4233`. `http://127.0.0.1:4233` is the same page. Safari finds the name from macOS 26 on, so an older Mac opens the number.
- The link it prints works for that run only. A bookmark of the address works once you opened that link. `icedepot serve --no-browser` prints the link without opening a browser.

</details>

## Set up your space at AWS

You need an AWS account of your own. If you have none, create one with the sign-up that AWS calls [Sign up for AWS (advanced)](https://docs.aws.amazon.com/accounts/latest/reference/getting-started.html), and choose the **paid plan** when it asks. AWS asks for a payment card. Do not use AWS's newer, shorter sign-up: the setup below does not work in an account made with it, because AWS does not allow the everyday user that IceDepot needs there.

> [!WARNING]
> **Do not archive in an account on the free plan.** AWS closes a free plan account after 6 months, or sooner when its credits are used up, and deletes what is in it 90 days later. With the paid plan you pay only for what you use.
>
> To check your account, sign in to AWS with your account email, not as the everyday IceDepot user, who cannot see it: the first page shows the days left of a free plan. If you see them, [upgrade the account](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) before you archive anything. Accounts created before 15 July 2025 have no free plan.

Then start IceDepot and press **Set up your archive** on the first page. It shows every step, one after the other, and marks the ones it finds done. There are four parts:

1. **Create the stack in AWS.** You download a file from IceDepot and give it to AWS, which then prepares everything: your private storage space, and a user for every day. On the AWS form you choose:
   - the **region**, where your files will be. US East (N. Virginia) and Ireland are among the cheapest. You cannot change it later without starting again;
   - your **email address**, for the message that says restored files are ready;
   - a **monthly cost alert**. AWS writes to you when your bill goes above it. It is $5 unless you change it;
   - a **user name** for your everyday user. Keep `icedepot` or choose another;
   - a **first password** for that user, at least 14 characters.

   Look at the name and the password again before you go on: your browser or password manager can fill them in by itself, for example with your email.
2. **Confirm the email from AWS.** AWS sends you an email called "AWS Notification - Subscription Confirmation". Press **Confirm subscription** in it. Without this, you get no email when restored files are ready.
3. **Turn on MFA for your IceDepot user.** This asks for a code from your phone besides your password. You can archive without it, but deleting from the archive needs it.
4. **Sign in on this computer.** See below.

When you are done, press **Check again**. IceDepot says **Your archive is set up**.

IceDepot never asks for your AWS password. You type it only on AWS's own pages.

<details>
<summary><b>For technical users:</b> what the setup creates</summary>

One CloudFormation stack named `icedepot`: a private, encrypted, versioned bucket named `icedepot-<account ID>-<region>`, an IAM user, two roles (`IceDepotUser` for every day, `IceDepotAdmin` with MFA for deleting), a budget alert, and a small function that sends the restore email. Every part and permission is explained in [Who can do what in AWS](../aws-access.md#what-the-setup-creates-and-why).

`icedepot setup aws` saves the template (`icedepot-setup.yaml`) and prints the same steps in a terminal. `--region ap-southeast-2` tells IceDepot where your archive is when it is not in the region of your AWS settings.

</details>

## Sign in

1. Press **Sign in to AWS** in IceDepot. The first time, it may ask you to install the **AWS CLI**, a free program from Amazon, and shows you how.
2. Choose the region of your archive and press **Sign in to AWS**.
3. A page of AWS opens. Sign in there with your everyday IceDepot user, not with your account email.

You stay signed in for up to 90 days. After that, IceDepot asks you to sign in again.

When the menu says **Archive healthy**, you are ready to [archive your first folder](archive.md).

> [!NOTE]
> On a computer that other people use, choose a shorter time than 90 days: put a smaller number in **SignInDays** on the AWS form. Someone who copies your sign-in from the computer could use it until it ends. And [sign out](look-after.md#sign-out) when you are done.

<details>
<summary><b>For technical users:</b> how the sign-in works</summary>

IceDepot runs `aws login` (AWS CLI 2.32 or newer) in the background and never sees a password, a code or a key. You can run `aws login` in a terminal yourself. The sign-in is a file under `~/.aws/login/cache/`. With it, IceDepot takes the `IceDepotUser` role, which can upload, list and restore, but cannot delete archived files.

If your AWS profile holds access keys, Identity Center or another role, IceDepot leaves it alone and says how to use a profile of its own. More: [How long a sign-in lasts](../aws-access.md#how-long-a-sign-in-lasts).

</details>

[Guide](README.md) · Next: [2. Archive your files](archive.md)
