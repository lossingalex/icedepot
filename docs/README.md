# IceDepot documents

To learn how to use IceDepot, read the [user guide](guide/README.md). The other files here explain the AWS access and hold the plan written before the build started, the source material for the first OpenSpec specs.

| File | What it is |
|---|---|
| [`guide/`](guide/README.md) | The user guide: get started, archive, browse, restore, look after the archive, questions, and two pages for technical users (commands, and how it works behind). |
| `aws-access.md` | For people using IceDepot: who can do what in the AWS account (the IceDepot user, the two roles, MFA, root) and how to open the archive in the console. |
| `SPEC.md` | IceDepot project spec v0.1 (2026-12-09, pre-build review applied 2026-12-10). It covers the product scope, architecture, roadmap, decisions and the build brief for coding agents (section 20). |

## How the plan is used

- Once OpenSpec is set up (milestone M0), the specs in `openspec/specs/` become the source of truth for how IceDepot behaves. Every change to behaviour goes through an OpenSpec change proposal.
- `SPEC.md` then stays as a reference: the context, the reasoning and the decision log behind those specs. Update it only when the plan itself changes (scope, roadmap, decisions).
