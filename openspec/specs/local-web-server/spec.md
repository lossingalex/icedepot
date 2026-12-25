# local-web-server Specification

## Purpose

Defines how IceDepot's local web server listens and protects itself, so that only the browser tab opened by the user can use it, even though it runs on the user's own machine.

## Requirements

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

### Requirement: Launch token
At each start the server SHALL create a new random launch token of at least 128 bits. The launch URL SHALL carry it once; on that first request the server SHALL set it as an HttpOnly, SameSite=Strict, path-wide cookie and redirect to the same page without the token in the URL. Every other request without a valid token cookie SHALL be rejected with status 403.

#### Scenario: Opening the launch URL
- **WHEN** the browser opens the launch URL
- **THEN** the server sets the token cookie and redirects to the home page, whose URL no longer contains the token

#### Scenario: Request without the cookie
- **WHEN** a request arrives without the token cookie, or with a wrong token
- **THEN** the server answers 403 and shows no IceDepot content

#### Scenario: Token from an earlier run
- **WHEN** the browser still has the cookie from a previous run
- **THEN** the server answers 403, because each run has a new token

#### Scenario: Token with other characters
- **WHEN** a launch URL or cookie carries a token with characters outside ASCII
- **THEN** the server answers 403, as for any wrong token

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

### Requirement: Security headers
Every response SHALL include a strict Content Security Policy that allows only resources from the app itself (`default-src 'self'`, no inline scripts, `frame-ancestors 'none'`), plus `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` and `Cache-Control: no-store`; vendored files SHALL have `no-cache` instead. The browser SHALL send the page's own origin on same-origin form posts, and no referrer to any other origin.

#### Scenario: Any page
- **WHEN** the browser loads any page
- **THEN** the response carries the Content Security Policy and the other security headers

#### Scenario: Link to another site
- **WHEN** the user follows a link from an IceDepot page to another site
- **THEN** the browser sends no Referer header

#### Scenario: Vendored files
- **WHEN** the browser loads the style sheet or a font a second time
- **THEN** it asks the server whether the file changed, and uses its own copy when it did not

### Requirement: No outside network calls
The server SHALL make network calls only to AWS endpoints, from the server process, and pages SHALL load no resource from outside the app (no CDN, no web fonts, no analytics). The browser SHALL never call AWS directly and SHALL never receive AWS credentials.

#### Scenario: Offline
- **WHEN** the computer has no internet connection
- **THEN** the home page loads completely, with its styles, and says that AWS cannot be reached

#### Scenario: Only AWS
- **WHEN** IceDepot runs
- **THEN** every outgoing connection goes to an AWS endpoint

### Requirement: CSRF token on forms
Every form that changes state SHALL carry a hidden CSRF token derived from the launch token, and the server SHALL reject with status 403 a POST whose form token is missing or wrong, even with a valid cookie.

#### Scenario: Form post with the token
- **WHEN** the archive page posts its form with the hidden token
- **THEN** the server accepts it

#### Scenario: Form post without the token
- **WHEN** a POST with the cookie but no form token reaches the server
- **THEN** the server answers 403 and does nothing

### Requirement: No error details in responses
When a request fails on an error that is not one of IceDepot's own messages for the user, the server SHALL answer with a fixed text that says what failed and that the details are in the terminal window where IceDepot runs, and SHALL write the error to its log there instead. A response SHALL never hold the text or traceback of such an error.

#### Scenario: Preview download fails
- **WHEN** S3 refuses the download of a preview with an error naming a local path
- **THEN** the preview route answers 502 with a fixed text, and the path appears only in the log

#### Scenario: Unexpected error during a page run
- **WHEN** a page run stops on an error IceDepot does not expect
- **THEN** the run page says IceDepot stopped on an unexpected error and where the details are, without the error's text, and the log holds the error with its traceback

#### Scenario: Adding to the restore basket fails
- **WHEN** adding files to the restore basket fails because the restore file cannot be written
- **THEN** the add route answers 503 with a fixed text that points to the terminal window, and the error's text appears only in the log

#### Scenario: Restore basket cannot be changed
- **WHEN** taking files out of the restore basket, or emptying it, fails because the restore file cannot be written
- **THEN** the route answers 503 with a fixed text that points to the terminal window, and the error's text appears only in the log

#### Scenario: Catalog cannot be read on a browse page
- **WHEN** the folder view, timeline, gallery or search endpoint cannot read the catalog
- **THEN** it answers 503 (500 for the search endpoint) with a fixed text that points to the terminal window, and the catalog's path appears only in the log

### Requirement: Page for a tab without the session
When a browser asks for a page without a valid token, the 403 answer SHALL be a readable page that says the session is not open in this tab and how to open it, with no other IceDepot content. Its policy SHALL allow nothing but its own style block, by hash. Other programs SHALL get the same in plain text.

#### Scenario: Old tab
- **WHEN** the user reloads a tab from an earlier run in the browser
- **THEN** the page says that the session is not open here and names the terminal link and `icedepot service open`

#### Scenario: Not a browser
- **WHEN** a program that does not accept HTML asks without the token
- **THEN** it gets status 403 with plain text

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
