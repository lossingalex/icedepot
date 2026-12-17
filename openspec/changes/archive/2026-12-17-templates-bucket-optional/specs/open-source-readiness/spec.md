## MODIFIED Requirements

### Requirement: Public template hosting step
`docs/going-public.md` SHALL list hosting a public copy of the CloudFormation template `aws/icedepot-setup.yaml` as an optional step kept in the backlog, not needed to make the repository public and done only if the maintainer decides so later. The download from the setup page and `icedepot setup aws` SHALL stay the supported ways to get the template. If the step is done, the template SHALL be hosted in a small S3 bucket used for templates only, never an archive bucket. Only the template files SHALL be public, each under a versioned file name, and the step SHALL end with adding the "Launch stack" link to the README.

#### Scenario: Going public without the templates bucket
- **WHEN** the maintainer makes the repository public
- **THEN** `docs/going-public.md` marks the template-hosting step as optional, and people still get the template from the setup page or `icedepot setup aws`

#### Scenario: Following the step
- **WHEN** the maintainer decides to host the template and follows the template-hosting step in `docs/going-public.md`
- **THEN** the step says to create a separate bucket for templates only, to make only the template files public, to upload the template under a versioned name, and to add the "Launch stack" link to the README

#### Scenario: Archive bucket stays private
- **WHEN** the maintainer reads the template-hosting step
- **THEN** it says in plain words never to make an archive bucket or any object in it public
