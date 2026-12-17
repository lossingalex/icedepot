# IceDepot source specs

This folder holds the specs written before the build started. They are the source material for the first OpenSpec specs.

| File | What it is |
|---|---|
| `aws-access.md` | For people using IceDepot: who can do what in the AWS account (the IceDepot user, the two roles, MFA, root) and how to open the archive in the console. |
| `SPEC.md` | IceDepot project spec v0.1 (2026-12-09, pre-build review applied 2026-12-10). It covers the product scope, architecture, roadmap, decisions and the build brief for coding agents (section 20). |

## How these files are used

- Once OpenSpec is set up (milestone M0), the specs in `openspec/specs/` become the source of truth for how IceDepot behaves. Every change to behaviour goes through an OpenSpec change proposal.
- This folder then stays as a reference archive: the context, the reasoning and the decision log behind those specs. Update it only when the plan itself changes (scope, roadmap, decisions).
