# IceDepot

[![CI](https://github.com/lossingalex/icedepot/actions/workflows/ci.yml/badge.svg)](https://github.com/lossingalex/icedepot/actions/workflows/ci.yml)

IceDepot archives your photos, videos and other files to **Amazon S3 Glacier Deep Archive** (about $1 to $2 per TB per month in most regions), verifies every file, and lets you browse, search and preview the archive without restoring anything.

- **Never deletes your local files.** IceDepot only reads them (the only files it removes are its own: temporary copies from the Apple Photos import, once verified, and previews it saved on your computer, when they pass their size limit): it copies them to the archive, makes thumbnails and checks every upload. Then it tells you which local copies are verified and safe to delete, and you delete them yourself.
- **Browse without restoring.** Thumbnails and previews live in normal S3 storage, so the archive can be scrolled and searched instantly while the originals stay in Deep Archive.
- **Your files stay plain.** One S3 object per file, original names and folders kept, and a README in the bucket. Anyone can recover the files with the AWS console or CLI, even without IceDepot.
- **Cost-aware.** Every upload and restore shows its cost first.

## Status

**Pre-alpha.** IceDepot is being built in the open and is not ready for real data yet. Nothing has been released. The plan, roadmap and decisions are in [docs/SPEC.md](docs/SPEC.md).

## Install

IceDepot is not released yet. It needs [uv](https://docs.astral.sh/uv/getting-started/installation/), which also installs Python for you. Then install the latest code and start it:

```sh
uv tool install https://github.com/lossingalex/icedepot/archive/refs/heads/main.zip
icedepot
```

IceDepot opens in your browser. It runs on your own computer only, at `http://icedepot.localhost:4233`. If you want, your phone can [send it photos](docs/guide/phone.md) over your home Wi-Fi. Press Ctrl+C in the terminal to stop it.

Never used a terminal? [Get started](docs/guide/get-started.md) goes through it step by step, with the setup of your AWS account.

Other ways to run it:

- From a clone: `git clone https://github.com/lossingalex/icedepot.git`, then `uv sync` and `uv run icedepot`.
- As a tool from a clone or with Git: `uv tool install <path-to-clone>` or `uv tool install git+https://github.com/lossingalex/icedepot.git`.
- Once the first alpha is on PyPI: `uvx icedepot`.

## User guide

![The library: photos by month, four of them ticked to be restored](docs/guide/images/library.webp)

**[Read the user guide](docs/guide/README.md).** It is written for everyone. Technical details are in parts of their own, marked "For technical users".

| Page | What you learn |
|---|---|
| [Get started](docs/guide/get-started.md) | Install, set up your AWS account once, sign in |
| [Archive your files](docs/guide/archive.md) | Choose, check the price, upload, free up space |
| [Look through your archive](docs/guide/browse.md) | Library, search, folders, sorting files, sharing |
| [Get files back](docs/guide/restore.md) | Ask for files, wait, download them |
| [Look after your archive](docs/guide/look-after.md) | Health, several computers, updates, deleting |
| [Import from Apple Photos](docs/guide/apple-photos.md) | On a Mac, from the terminal |
| [Questions and problems](docs/guide/questions.md) | Costs, common messages and what to do |

For technical users: [all commands](docs/guide/commands.md), [how it works behind](docs/guide/how-it-works.md), and [who can do what in your AWS account](docs/aws-access.md).

## Limitations

On macOS, IceDepot makes thumbnails and previews of HEIC photos and videos with the system's own Quick Look, and preview clips with the system's `avconvert`, so there is no limitation.

On Windows and Linux:

- HEIC photos get no thumbnail for now. They are still archived and verified, with their capture date, size and camera.
- Videos get a poster, a thumbnail and a preview clip only if ffmpeg is installed. Without it, videos are still archived and verified, with their capture date, and the archive summary lists them.
- Preview clips also need an H.264 encoder in that ffmpeg (libx264, OpenH264, or the one built into Windows). The ffmpeg of the `video` extra and most system packages have one; IceDepot tries each in turn and lists the videos it could not make a clip of.

IceDepot does not include ffmpeg because the common ffmpeg builds, and the HEIC and H.265 (HEVC) codecs they contain, are licensed under the GPL, while IceDepot is Apache-2.0. You can decide to install ffmpeg yourself, in one of two ways:

- **With uv:** run `uv tool install --reinstall "icedepot[video] @ https://github.com/lossingalex/icedepot/archive/refs/heads/main.zip"`, or in a clone `uv sync --extra video`. This adds the optional `imageio-ffmpeg` package, which brings its own ffmpeg.
- **System-wide:** install ffmpeg so that the `ffmpeg` command works in a terminal, for example `winget install ffmpeg` on Windows, or `sudo apt install ffmpeg` on Debian and Ubuntu (or your distribution's package manager). IceDepot uses the `ffmpeg` it finds on the PATH first.

IceDepot runs ffmpeg as a separate program, only to read a frame from your local video files and write a short preview clip into a temporary folder of its own.

On Windows, IceDepot opens files and folders whose full path is longer than 260 characters itself, even when Windows' long path setting is off. A file another program keeps open for itself (an email data file, a file being synced) is tried again for a few seconds, then listed as in use: close that program and archive the folder again.

On Linux and other systems, IceDepot cannot keep the computer awake during long runs yet, and says so when a run starts. Keep the computer awake yourself, or run the same command again if it went to sleep.

## Privacy

No telemetry, ever. IceDepot talks only to AWS endpoints in your own account, with your own short-lived credentials.

## How IceDepot is built

IceDepot is built with AI coding agents, using [OpenSpec](https://github.com/Fission-AI/OpenSpec) for spec-driven development ([specs](openspec/specs/)). To work on it, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Disclaimer

IceDepot is provided "as is", without warranty. Use it at your own risk and keep your own backups. See the [Apache License 2.0](LICENSE), sections 7 and 8.

IceDepot is an independent project, not affiliated with or endorsed by Amazon Web Services.

## License

[Apache License 2.0](LICENSE). See also [NOTICE](NOTICE).
