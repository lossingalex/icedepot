# Spec Delta

## ADDED Requirements

### Requirement: Setup command
`icedepot setup aws` SHALL save the bundled setup template to a file and print the console steps to deploy it, as the `aws-setup-stack` capability describes.

#### Scenario: Help lists setup
- **WHEN** the user runs `icedepot --help`
- **THEN** the output lists `setup` and `status` with their descriptions

### Requirement: Status command
`icedepot status` SHALL print who is signed in and the bucket health results, and exit with status 0 when no check reports Problem and 1 otherwise.

#### Scenario: Not signed in
- **WHEN** no AWS session is found
- **THEN** `icedepot status` says so, prints the sign-in steps and exits with status 1
