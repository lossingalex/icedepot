# Proposal

## Why

The maintainer wants to send photos from an iPhone to the archive over the home Wi-Fi (2026-12-25): open an address in Safari, pick photos, and let the computer archive them to Deep Archive. Today IceDepot answers its own computer only and has no login, so a phone cannot reach it. The plan said "no mobile for now": this adds a small page for a phone, not an app.

## What Changes

- **Settings** gets a part "Your phone over Wi-Fi": a switch, off at each start, and a password in plain text. Both are forgotten when IceDepot stops. When it is on, the page shows the address to open on the phone, the password, and which devices signed in.
- **The phone page**: sign in with the password, pick photos and videos, watch them arrive on the computer, see the cost, and press Archive. A second page shows the archived photos and videos.
- The computer itself needs no password, as before.
- The files from the phone stay in `Pictures/IceDepot from phone/<date and time>` on the computer. They show in "Your list" like any other folder, and IceDepot says when they are safe to delete there. It does not delete them.
- `docs/SPEC.md` (platforms, 2.3 and 10.2) says so, with the user guide.

## What was checked about iPhones

From Apple's documentation and the source of WebKit, Safari's engine (2026-12-25). None of it was tried on a real iPhone.

- Safari hands over a **copy**: photos as JPEG, videos as H.264, unless the person taps **Options** in the photo picker and chooses the format **Current** (WebKit has kept originals behind a setting that is off since April 2024). Videos chosen from the photo library are converted even then. A web page cannot change this.
- The picker leaves out the **place** of a photo unless **Location** is turned on in the same Options.
- A **Live Photo** arrives as its photo. The moving part does not come along.
- A file chosen from the **Files** app arrives as it is.
- Safari needs no permission for the local network, and a Mac needs none to accept connections (Apple TN3179). The firewall of the computer may ask once.
- With Safari's "Not Secure Connection Warning" on, an address without HTTPS may be refused.

So the page says this before the person picks, counts what arrived by type and how many photos have no place, and never says that a photo may be deleted from the phone. The guide points to the Apple Photos import, which keeps everything, for people whose Mac has the same photos.

## Decisions

- **A second, small app, not the same one with a filter.** The phone gets its own FastAPI app that has only the routes a phone needs. Settings, delete, restore, share, sign-in to AWS, local folders and the search are not in it, so a mistake in a filter cannot open them. It runs in its own server, started and stopped by the switch; the server of the computer keeps listening on loopback only.
- **A phone can view and add photos, nothing else** (decided by Alex, 2026-12-25). Deleting, settings and the AWS sign-in stay on the computer.
- **The password is `ice-` and 4 random letters or digits**, new at each start (decided by Alex, 2026-12-25), and the person may write another one. A fixed one would be known to all, since the code is public. The 31 letters and digits that do not look alike give 923,521 passwords, and guessing ends after 30: about one chance in 30,000.
- **HTTP, said plainly.** The connection is not encrypted by IceDepot: another person on the same Wi-Fi could read the password and the pictures. HTTPS would need a certificate the iPhone trusts: a self-made one shows a full-page warning in Safari at each new certificate, and teaches people to ignore it; a real one needs a public name and a server outside, which breaks safety rule 5. So Settings says to use it at home only, never on public Wi-Fi, and not to reuse a password. The switch is off by default.
- **Only the home network.** The server listens on one private IPv4 address of the computer (10/8, 172.16/12, 192.168/16), never on all addresses, so not on a VPN or a public address. On another network the computer has another address and nothing listens there. A visitor from a public address is refused, even when a router forwards the port. With no private address the switch says why it stays off.
- **Guessing is slow, then ends.** After 5 wrong passwords everybody waits 30 seconds; after 30 in all, the access turns itself off and Settings says so.
- **A file gets its name when it is whole.** Each sending gets a new folder. While a file arrives it has no name on the disk (`tempfile.TemporaryFile` in the same folder tree, which the system removes when it is closed); once all of it is there it is copied under its own name, never over another one. So nothing is deleted by IceDepot, and no half photo looks like a whole one. It needs twice the size of the file for a moment.
- **The normal archive does the rest.** What arrived becomes a review in the list of the computer (`ArchiveRunner.plan` with the names), with the folder of the archive the person chose. Nothing is uploaded to AWS before the person presses Archive, on the phone or on the computer, with the cost in front of them.
- **Photos and videos only**, by the end of the name.
- **uvicorn stays below its next version (`<0.59`).** The limits on connections (`web/wifi.py`) build on its inner parts, which a later version may change. Dependabot proposes the next one and the tests over real connections tell whether it fits.
- **No terminal command.** The switch belongs to a running server and is made to be forgotten; the maintainer asked for it in Settings.

## Not in this change

- An app for iPhone, HTTPS, more than one user, restore or share links from the phone.
- Saving the switch or the password for the next start.
- A QR code for the address.

## Impact

- New: `core/phone.py`, `web/phone.py` (the phone's app), `web/wifi.py` (the switch), templates `phone/*.html`, `phone.css`, `phone.js`. Changed: `core/awake.py`, `web/app.py`, `web/security.py`, `web/settings_page.py`, `web/shell.py`, `cli/main.py`, two templates. No new dependency, no new AWS call, no change to the setup template or the catalog.
- Safety rules: none is changed. IceDepot answers devices of the home network when the person turns this on; it still calls nobody but AWS (rule 5).
