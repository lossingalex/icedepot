## MODIFIED Requirements

### Requirement: Localhost only
The server of the computer's own pages SHALL listen on the loopback addresses only (127.0.0.1, and ::1 where the computer has it), and SHALL never listen on other interfaces. Its port SHALL be the one the user chose, or else 4233, or else a random free one when 4233 is taken. Only the separate server for a phone (specs/phone-access) SHALL listen on an address of the home network, and only while the user has turned it on.

#### Scenario: Other machines
- **WHEN** another machine on the same network tries to connect to the server's port on the computer's network address, and the access over Wi-Fi is off
- **THEN** the connection is refused, because the server listens on loopback only

#### Scenario: Other machines with the access on
- **WHEN** the access over Wi-Fi is on and another machine asks for a page of the computer, such as `/settings`, with or without a password
- **THEN** it gets no such page

#### Scenario: The usual port is taken
- **WHEN** another program, or another IceDepot, uses port 4233 and the user starts IceDepot without `--port`
- **THEN** it starts on a random free port and the printed link names it

### Requirement: Host header check
The server SHALL reject with status 400 any request whose Host header is not `127.0.0.1:<port>`, `localhost:<port>` or `icedepot.localhost:<port>` for its own port, to block DNS-rebinding attacks.

#### Scenario: DNS rebinding
- **WHEN** a request arrives with the Host header `evil.example:<port>`
- **THEN** the server answers 400

#### Scenario: Another name under localhost
- **WHEN** a request arrives with the Host header `other.localhost:<port>`
- **THEN** the server answers 400

### Requirement: Origin check on state-changing requests
For any request other than GET, HEAD or OPTIONS, the server SHALL reject with status 403 a request whose Origin header is present and is not `http://` followed by one of the hosts the Host header check accepts, including the opaque origin `null`. The server SHALL send no CORS headers.

#### Scenario: Cross-site POST
- **WHEN** a page on another site sends a POST to the server with its own Origin
- **THEN** the server answers 403

#### Scenario: Opaque origin
- **WHEN** a POST arrives with the header `Origin: null`
- **THEN** the server answers 403

#### Scenario: Form on an IceDepot page
- **WHEN** the user submits a form on an IceDepot page in the browser
- **THEN** the browser sends the page's own origin and the server accepts the request

#### Scenario: No CORS
- **WHEN** a request carries any Origin header
- **THEN** the response has no `Access-Control-Allow-Origin` header

## ADDED Requirements

### Requirement: Friendly address
The launch URL SHALL use the name `icedepot.localhost`, so the address in the browser reads `http://icedepot.localhost:4233`. It SHALL use 127.0.0.1 instead on macOS before version 26, where Safari cannot find such a name, and when another program listens on ::1 at the same port, so that the launch token is never sent to it. The address with 127.0.0.1 SHALL keep working everywhere. IceDepot SHALL ask no name server for this name.

#### Scenario: Usual start
- **WHEN** the user starts IceDepot on Windows, Linux, or macOS 26 or newer
- **THEN** the browser opens `http://icedepot.localhost:4233`

#### Scenario: Older Mac
- **WHEN** the user starts IceDepot on macOS 15
- **THEN** the browser opens the address with 127.0.0.1, and the terminal also gives the friendly link for Chrome and Firefox

#### Scenario: Someone else on the IPv6 address
- **WHEN** another program already listens on ::1 at the same port
- **THEN** the link uses 127.0.0.1

#### Scenario: Bookmark after a restart
- **WHEN** the user opens a bookmark of the friendly address in a browser that did not open the link of this run
- **THEN** the page says how to open IceDepot, as for any tab without the session
