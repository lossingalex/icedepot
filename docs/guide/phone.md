# Add photos from your phone

[Guide](README.md) · Back to: [2. Archive your files](archive.md)

You can send photos and videos from your phone to your computer over your home Wi-Fi, and archive them from the phone. You can also look at your archive there. There is no app to install: it works in the browser of your phone, such as Safari on an iPhone.

A phone can only add and look. Settings, restores, deleting and the sign-in to AWS stay on the computer.

> [!NOTE]
> This part is new and was not yet tried with a real iPhone. Start with a few photos, and look at them in the archive before you rely on it.

![Three pages on a phone: choosing photos, the price, and the photos in Deep Archive](images/phone.webp)

## Turn it on

1. On the computer, open **Settings** in the menu and go to **Your phone over Wi-Fi**.
2. There is a password, such as `ice-7kf3`. Keep it, or type your own.
3. Press **Turn on**. If your computer asks whether IceDepot or Python may accept connections, allow it for private networks.
4. Connect the phone to the same Wi-Fi. In its browser, type the address that Settings shows, such as `http://192.168.1.20:4233`. The start, `http://`, is part of it.
5. Type the password.

It is off again each time IceDepot stops, and the password is forgotten. Turn it on when you need it, and off when you are done.

> [!WARNING]
> Use this at home only, never on the Wi-Fi of a café or a hotel. The connection is not encrypted, so others on the same Wi-Fi could read the password and your photos. Do not use a password that you use elsewhere.

## Send photos

1. Press **Choose photos and videos** and pick them.
2. On an iPhone, tap **Options** in the list of photos first. Under Format, choose **Current**, and turn on **Location**. See [what an iPhone leaves out](#what-an-iphone-leaves-out).
3. Under **Save them in this IceDepot folder**, choose where they go, or leave it. It works [as on the computer](archive.md#where-the-files-go): type a name such as `photo/mobile`, or pick a folder you have. Then press **Send to the computer**. Keep the page open and the phone unlocked until everything is sent.
4. Look at the price and press **Archive**. Now you can close the page: the computer does the rest, as long as it is on and IceDepot runs.

If the Wi-Fi is lost in the middle, press **Send the rest**. Photos that did not arrive whole are never archived.

## What an iPhone leaves out

Safari does not hand the originals to a web page by itself. IceDepot cannot change that, but you can:

| | Without changes | What you can do |
|---|---|---|
| Photos | A converted copy (JPEG) | **Options**, Format **Current** |
| Place | Left out | **Options**, turn on **Location** |
| Live Photo | Only the photo, not the moving part | Archive it [from a Mac](apple-photos.md) |
| Videos | A converted copy, also with **Current** | Archive it [from a Mac](apple-photos.md) |

Check these options each time you choose. When the photos have arrived, the page says how many of each type came and how many have no place.

**So do not delete a photo from your phone only because its copy is in the archive.** Look at the copy first. If your Mac has the same photos, the [import from Apple Photos](apple-photos.md) keeps everything.

## The copies on your computer

What you send stays in your Pictures folder, in **IceDepot from phone**, with one folder for each time you sent something. On the computer, **Archive** lists it too and says when those copies are safe to delete. IceDepot does not delete them.

## It does not work

| What you see | What to do |
|---|---|
| The page does not open on the phone | Check that both are on the same Wi-Fi, not on a guest network, and that no VPN is on. Look at the firewall of the computer |
| Safari says that the connection is not secure | Continue, if you are at home. If it refuses, turn off **Not Secure Connection Warning** in the Safari settings of the iPhone for that time |
| Settings says that the computer is not on a home network | Connect it to your Wi-Fi or router |
| Settings says that the address changed | Turn the access off, then on again |
| Too many wrong passwords | Wait half a minute. After 30 wrong ones IceDepot turns the access off and proposes a new password |
| The computer does not answer | Look if the computer is on, if IceDepot runs with the access on, and if the phone is on the same Wi-Fi. The page goes on by itself |
| Files were in the archive when this computer last looked | The computer could not ask AWS now. Keep the photos on your phone, sign in on the computer, and look again |
| The computer could not archive the files | Open IceDepot on the computer: the page of that folder says why |

<details>
<summary><b>For technical users:</b> how it works</summary>

- The phone gets an app of its own, with only the pages above, in a server of its own. It listens on one private address of the computer (10.x, 172.16 to 172.31, 192.168.x), on the port of the local pages, and only while the switch is on. The computer's own pages stay on loopback.
- Visitors from other addresses, other Host names and other origins are refused. A sign-in is a random cookie, kept in memory. After 5 wrong passwords everybody waits 30 seconds.
- There is no HTTPS: an iPhone would show a full-page warning for a certificate that IceDepot makes itself, and a real one needs a public name.
- A file gets its name in the folder only when all of it has arrived. Before that it has no name on the disk, so a lost connection leaves nothing behind. It needs twice its size, and 1 GB more, of free space.
- Before a sign-in, a visitor cannot send more than a password, and at most 40 connections stay open.
- The files you chose on the phone do not follow the rules on files to leave out.

</details>

[Guide](README.md) · Back to: [2. Archive your files](archive.md)
