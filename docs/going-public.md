# GitHub settings and going public

The repository was made public by the maintainer on December 17, 2026 (story S8). This page lists the GitHub settings and the going-public steps, with what is done and what is left. Source: `docs/SPEC.md`, section 16.

Each ticked item says how it is known: "checked" means read from the repository or the public GitHub API; "reported" means the maintainer set it in the GitHub UI and said so, because Claude Code sessions cannot read or change those settings.

## 1. Settings the maintainer sets by hand

Claude Code sessions cannot change these through the GitHub API, so the maintainer sets them in the GitHub UI.

**Settings → General**
- [x] Pull Requests: allow **squash merging** only (turn off "Allow merge commits" and "Allow rebase merging"). Checked.
- [x] Pull Requests: turn on **Automatically delete head branches**. Checked.
- [x] Features: issues on, wiki off, discussions off. Checked.

**Settings → Actions → General**
- [x] Workflow permissions: **Read repository contents and packages permissions** (read-only default), and GitHub Actions cannot create or approve pull requests. Reported.
- [x] Fork pull request workflows from outside collaborators: **Require approval for all outside collaborators**. Reported.

**Settings → Advanced Security** (or "Code security")
- [x] **Dependabot alerts** on, with malware alerts. Reported.
- [x] **Dependabot security updates** on. Checked.
- [x] **CodeQL** default setup on (Python and GitHub Actions). Checked.

**Already in place**
- Labels: `good first issue`, `help wanted`, `platform:mac`, `platform:windows`.
- Dependabot version updates: `.github/dependabot.yml` (weekly, Python dependencies and GitHub Actions).

## 2. Going public

In this order:

1. [x] **Secret scan of the full history.** The CI job "secret scan (full history)" is green on `main`. To check by hand: `gitleaks git --redact --verbose .` on a full clone. Checked.
2. [ ] **Review the README:** status, install command, disclaimer, AWS non-affiliation notice.
3. [x] **Make it public:** Settings → General → Danger Zone → Change visibility. Done on December 17, 2026. Checked.
4. [x] **Branch protection on `main`:** the `protect-main` ruleset blocks deletion and force pushes, and requires a pull request with squash merge only. Checked. Required status checks are not set yet: see the backlog below.
5. [x] **Security settings:** secret scanning with push protection on, private vulnerability reporting on (`SECURITY.md` points to it). Checked.
6. [ ] **Discussions** on, if wanted.
7. [ ] **Topics:** aws, s3, glacier, archive, photos, python.
8. [x] **CI cost plan:** Actions minutes are free for public repositories, so every pull request now runs the full matrix: Linux and Windows with Python 3.11 to 3.13 in `ci.yml`, and macOS with Python 3.11 to 3.13 in `macos.yml`.
9. [ ] **First release tagged**, if not done yet (story S10).
10. [x] **Licenses of the media dependencies.** Decided: the default install has no GPL code (checked by the license check in CI, which installs without extras). `pillow-heif` and `imageio-ffmpeg` are not required. macOS uses Quick Look for HEIC and video thumbnails. On Windows and Linux, HEIC photos get no thumbnail, and video thumbnails need an ffmpeg that the user installs, system-wide or with the opt-in `video` extra (`imageio-ffmpeg`, whose ffmpeg binary is a GPL-3.0 build). A bundled installer (a Mac or Windows app) must not include the `video` extra. Pillow stays (MIT-CMU). See Limitations in the README and NOTICE.

## 3. Backlog: decide later

- [ ] **Required status checks in the `protect-main` ruleset.** Decide once it is clear how long the CI runs take and whether they cause problems. Until then, a pull request can be merged by hand without waiting for them. If they are added, require the jobs of `ci.yml` (the `check` jobs for Linux and Windows, which are skipped on `main` when the pull request already passed them, "dependency audit", "license check", "OpenSpec validation" and "secret scan (full history)"), and leave the macOS jobs out: GitHub often gives them no runner, which would block merges.
- [ ] **Public copy of the setup template (optional).** Not needed to go public. Decide later whether a one-click "Launch stack" link is worth a public bucket; if not, skip this step. Until then, people get the template from the IceDepot setup page or `icedepot setup aws`. If it is done (CloudFormation reads template URLs only from S3, not from GitHub):
  - Create a small S3 bucket used for templates only, in the maintainer's account. Never use an archive bucket, and never make an archive bucket or any object in it public.
  - Turn off Block Public Access for this bucket only, as far as its policy needs, and add a bucket policy that allows `s3:GetObject` on the `templates/` prefix only. Listing stays off.
  - Upload `src/icedepot/aws/icedepot-setup.yaml` as `templates/icedepot-setup-<version>.yaml`. Never overwrite an uploaded file: each release gets a new name, so old links keep working.
  - Add the "Launch stack" link (the CloudFormation console URL with `templateURL` set to that file and a stack name) to the README and to the setup page.
