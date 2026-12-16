# Spec Delta

## ADDED Requirements

### Requirement: Public template hosting step
The going-public steps in `docs/going-public.md` SHALL include hosting a public copy of the CloudFormation template `aws/icedepot-setup.yaml` in a small S3 bucket used for templates only, never an archive bucket. Only the template files SHALL be public, each under a versioned file name, and the step SHALL end with adding the "Launch stack" link to the README.

#### Scenario: Following the step
- **WHEN** the maintainer follows the template-hosting step in `docs/going-public.md`
- **THEN** the step says to create a separate bucket for templates only, to make only the template files public, to upload the template under a versioned name, and to add the "Launch stack" link to the README

#### Scenario: Archive bucket stays private
- **WHEN** the maintainer reads the template-hosting step
- **THEN** it says in plain words never to make an archive bucket or any object in it public
