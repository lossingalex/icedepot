# GitHub settings and going public

The repository is private for now and can be made public on any day (story S8). This page lists the GitHub settings to keep while private, and the steps for the day it goes public. Source: `docs/SPEC.md`, section 16.

## 1. Settings for the maintainer to set by hand now

Claude Code sessions cannot change these through the GitHub API, so the maintainer sets them in the GitHub UI.

**Settings → General**
- [x] Pull Requests: allow **squash merging** only (turn off "Allow merge commits" and "Allow rebase merging"; already set).
- [x] Pull Requests: turn on **Automatically delete head branches** (already set).
- [x] Features: issues on, wiki off, discussions off (already set).

**Settings → Actions → General**
- [ ] Workflow permissions: **Read repository contents and packages permissions** (read-only default).
- [ ] Fork pull request workflows from outside collaborators: **Require approval for all outside collaborators**.

**Settings → Advanced Security** (or "Code security")
- [ ] **Dependabot alerts**: on.
- [ ] **Dependabot security updates**: on.

**Already in place**
- Labels: `good first issue`, `help wanted`, `platform:mac`, `platform:windows`.
- Dependabot version updates: `.github/dependabot.yml` (weekly, Python dependencies and GitHub Actions).

## 2. On the day the repository goes public

In this order:

1. [ ] **Secret scan of the full history.** The CI job "secret scan (full history)" must be green on `main`. To check by hand: `gitleaks git --redact --verbose .` on a full clone.
2. [ ] **Review the README:** status, install command, disclaimer, AWS non-affiliation notice.
3. [ ] **Make it public:** Settings → General → Danger Zone → Change visibility.
4. [ ] **Branch protection on `main`** (free for public repositories): require the CI checks to pass, no force pushes, no deletion.
5. [ ] **Security settings:** secret scanning with push protection on, private vulnerability reporting on (`SECURITY.md` points to it).
6. [ ] **Discussions** on, if wanted.
7. [ ] **Topics:** aws, s3, glacier, archive, photos, python.
8. [ ] **CI cost plan:** Actions minutes are free for public repositories, so in `.github/workflows/ci.yml` run the full matrix (macOS and Windows) on every pull request. Undo any change made only to save minutes while private, such as running routine CI on Linux only.
9. [ ] **Optional, in the backlog: public copy of the setup template.** Not needed to go public. Decide later whether a one-click "Launch stack" link is worth a public bucket; if not, skip this step. Until then, people get the template from the IceDepot setup page or `icedepot setup aws`. If it is done (CloudFormation reads template URLs only from S3, not from GitHub):
   - Create a small S3 bucket used for templates only, in the maintainer's account. Never use an archive bucket, and never make an archive bucket or any object in it public.
   - Turn off Block Public Access for this bucket only, as far as its policy needs, and add a bucket policy that allows `s3:GetObject` on the `templates/` prefix only. Listing stays off.
   - Upload `src/icedepot/aws/icedepot-setup.yaml` as `templates/icedepot-setup-<version>.yaml`. Never overwrite an uploaded file: each release gets a new name, so old links keep working.
   - Add the "Launch stack" link (the CloudFormation console URL with `templateURL` set to that file and a stack name) to the README and to the setup page.
10. [ ] **First release tagged**, if not done yet (story S10).
11. [x] **Licenses of the media dependencies.** Decided: the default install has no GPL code (checked by the license check in CI, which installs without extras). `pillow-heif` and `imageio-ffmpeg` are not required. macOS uses Quick Look for HEIC and video thumbnails. On Windows and Linux, HEIC photos get no thumbnail, and video thumbnails need an ffmpeg that the user installs, system-wide or with the opt-in `video` extra (`imageio-ffmpeg`, whose ffmpeg binary is a GPL-3.0 build). A bundled installer (a Mac or Windows app) must not include the `video` extra. Pillow stays (MIT-CMU). See Limitations in the README and NOTICE.
