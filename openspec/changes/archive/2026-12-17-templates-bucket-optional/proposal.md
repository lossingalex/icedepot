## Why

The public templates bucket (a public S3 copy of the setup template, for a one-click "Launch stack" link) was written as a step of going public. The maintainer wants to make the repository public without it, and decide later whether the link is worth a public bucket at all. People already get the template from the IceDepot setup page or `icedepot setup aws`.

## What Changes

- The template-hosting step in `docs/going-public.md` becomes optional and kept in the backlog: not needed to go public, done only if decided later.
- `docs/SPEC.md` section 9.1 says the same: the download from the setup page and `icedepot setup aws` are the supported paths, private or public; the "Launch stack" link is a backlog item.
- When the step is done, its rules stay as they were: a separate bucket for templates only, only the template files public, versioned names, never an archive bucket.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `open-source-readiness`: the public template hosting step is optional and not part of going public.

## Impact

- Docs only: `docs/going-public.md`, `docs/SPEC.md`.
- No code, dependency, IAM or workflow change. The five safety rules hold.
