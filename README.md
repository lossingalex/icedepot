# IceDepot

[![CI](https://github.com/lossingalex/icedepot/actions/workflows/ci.yml/badge.svg)](https://github.com/lossingalex/icedepot/actions/workflows/ci.yml)

IceDepot archives your photos, videos and other files to **Amazon S3 Glacier Deep Archive** (about $1 per TB per month), verifies every file, and lets you browse, search and preview the archive without restoring anything.

- **Never deletes your local files.** IceDepot only reads them: it copies them to the archive, makes thumbnails and checks every upload. Then it tells you which local copies are verified and safe to delete, and you delete them yourself.
- **Browse without restoring.** Thumbnails and previews live in normal S3 storage, so the archive can be scrolled and searched instantly while the originals stay in Deep Archive.
- **Your files stay plain.** One S3 object per file, original names and folders kept, and a README in the bucket. Anyone can recover the files with the AWS console or CLI, even without IceDepot.
- **Cost-aware.** Every upload and restore shows its cost first.

## Status

**Pre-alpha.** IceDepot is being built in the open and is not ready for real data yet. Nothing has been released. The plan, roadmap and decisions are in [docs/SPEC.md](docs/SPEC.md).

## Install

Not released yet. Once the first alpha is on PyPI, you will run it with [uv](https://docs.astral.sh/uv/):

```sh
uvx icedepot
```

To work on IceDepot itself, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Privacy

No telemetry, ever. IceDepot talks only to AWS endpoints in your own account, with your own short-lived credentials.

## How IceDepot is built

IceDepot is built with AI coding agents, using [OpenSpec](https://github.com/Fission-AI/OpenSpec) for spec-driven development ([specs](openspec/specs/)).

## Disclaimer

IceDepot is provided "as is", without warranty. Use it at your own risk and keep your own backups. See the [Apache License 2.0](LICENSE), sections 7 and 8.

IceDepot is an independent project, not affiliated with or endorsed by Amazon Web Services.

## License

[Apache License 2.0](LICENSE). See also [NOTICE](NOTICE).
