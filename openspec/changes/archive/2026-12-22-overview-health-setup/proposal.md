## Why

The first page showed the account, the region and five green checks, but not what is archived or what it costs, and nothing on what to do next. Health was spread over the first page, an audit page and a setup page, and the setup was eleven paragraphs in a row. Last step of the agreed redesign (2026-12-22).

## What Changes

- The overview shows the number of files, their size, the monthly cost and the files per year, then what waits for the user, the last runs, the files archived last, and one line each on the bucket, the catalog and the audit. The numbers come from this computer's records, so they are there without a sign-in.
- One health page at `/health` with the sign-in, the bucket checks, the catalog sync and the audit. `/audit` leads to it.
- The setup page has four phases. IceDepot marks what it finds (the stack, MFA, the sign-in); the person marks the rest. Finished phases are folded and the current one is open.
- `icedepot status` also prints how much is archived and whether MFA is on.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `home-page`: the overview.
- `bucket-health`, `aws-sign-in`, `catalog-sync`, `integrity-audit`: their results are on the health page.
- `aws-setup-stack`: setup in phases.
- `command-line`: `icedepot status`.

## Impact

- New `core/totals.py`; `core/cost.py` (`storage_per_month`), `core/sign_in.py` (`read_mfa`), `core/status.py`, `core/config.py` (`setup_done`), `setup_guide.py` (`phases`), `cli/main.py`.
- New `web/overview.py`, `web/health.py`, `web/setup.py`; templates, style sheet, tests, README, `docs/SPEC.md`, CHANGELOG.
- One more read-only AWS call, `iam:ListMFADevices` on the signed-in user, which the setup template already allows. No template change, no new dependency.
