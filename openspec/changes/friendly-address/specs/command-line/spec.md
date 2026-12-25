## MODIFIED Requirements

### Requirement: Start with one command
Running `icedepot` with no subcommand SHALL do the same as `icedepot serve`: start the local server, print the launch URL, and open it in the default browser.

#### Scenario: Plain start
- **WHEN** the user runs `icedepot`
- **THEN** the server starts on loopback only, the launch URL is printed, and the default browser opens it

### Requirement: Serve options
`icedepot serve` SHALL accept `--no-browser`, which prints the launch URL without opening a browser, and `--port <number>`, which listens on that port instead of 4747 (0 picks a random free one). It SHALL refuse to listen on any address other than loopback.

#### Scenario: No browser
- **WHEN** the user runs `icedepot serve --no-browser`
- **THEN** the launch URL is printed and no browser is opened

#### Scenario: Port in use
- **WHEN** the user runs `icedepot serve --port <number>` and that port is taken
- **THEN** the command exits with a non-zero status and a message that names the port
