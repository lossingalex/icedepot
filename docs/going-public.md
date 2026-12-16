# GitHub settings and going public

The repository is private for now and can be made public on any day (story S8). This page lists the GitHub settings to keep while private, and the steps for the day it goes public. Source: `docs/SPEC.md`, section 16.

## 1. Settings for the maintainer to set by hand now

Claude Code sessions cannot change these through the GitHub API, so the maintainer sets them in the GitHub UI.

**Settings → General**
- [ ] Pull Requests: allow **squash merging** only (turn off "Allow merge commits" and "Allow rebase merging").
- [ ] Pull Requests: turn on **Automatically delete head branches**.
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
8. [ ] **CI cost plan:** in `.github/workflows/ci.yml`, run the full matrix (macOS and Windows) on every pull request, since Actions minutes are free for public repositories.
9. [ ] **First release tagged**, if not done yet (story S10).
