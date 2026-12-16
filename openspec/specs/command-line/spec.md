# command-line Specification

## Purpose

Defines the `icedepot` command: how a user starts IceDepot from a terminal, which options it takes, and what it prints and returns.

## Requirements

### Requirement: Start with one command
Running `icedepot` with no subcommand SHALL do the same as `icedepot serve`: start the local server, print the launch URL, and open it in the default browser.

#### Scenario: Plain start
- **WHEN** the user runs `icedepot`
- **THEN** the server starts on 127.0.0.1, the launch URL is printed, and the default browser opens it

### Requirement: Serve options
`icedepot serve` SHALL accept `--no-browser`, which prints the launch URL without opening a browser, and `--port <number>`, which listens on that port instead of a random free one. It SHALL refuse to listen on any address other than 127.0.0.1.

#### Scenario: No browser
- **WHEN** the user runs `icedepot serve --no-browser`
- **THEN** the launch URL is printed and no browser is opened

#### Scenario: Port in use
- **WHEN** the user runs `icedepot serve --port <number>` and that port is taken
- **THEN** the command exits with a non-zero status and a message that names the port

### Requirement: Version
`icedepot --version` SHALL print `icedepot <version>`, where the version is the installed package version, and exit with status 0.

#### Scenario: Version output
- **WHEN** the user runs `icedepot --version`
- **THEN** it prints `icedepot 0.1.0a1` (the current version) and exits with status 0

### Requirement: Help
`icedepot --help` SHALL list the available commands with a one-line description each.

#### Scenario: Help output
- **WHEN** the user runs `icedepot --help`
- **THEN** the output lists `serve` with its description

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
