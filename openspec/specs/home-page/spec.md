# home-page Specification

## Purpose

Defines the first page IceDepot serves: a home page that confirms the app runs, shows its version and status, and states the promise that it never deletes local files.

## Requirements

### Requirement: Home page content
The home page SHALL show the name IceDepot, the installed version, the pre-alpha status ("not ready for real data yet"), the statement that IceDepot never deletes, moves or trashes local files, a link to the archive page, the AWS sign-in state and, when signed in through the IceDepot roles, the bucket health results.

#### Scenario: First start
- **WHEN** the user opens the launch URL
- **THEN** the home page shows IceDepot, its version, the pre-alpha status, the never-deletes-local-files statement and a link to the archive page

#### Scenario: Signed in with a healthy bucket
- **WHEN** the person is signed in and the setup stack is deployed
- **THEN** the home page shows who is signed in and every health check

#### Scenario: Not set up yet
- **WHEN** no session is found or the setup stack is missing
- **THEN** the home page links to the setup page

### Requirement: Works without JavaScript
The home page SHALL be fully readable with JavaScript turned off, and SHALL include no inline script.

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** the home page shows all its content

### Requirement: Health endpoint
The server SHALL answer `GET /healthz` (with the token cookie) with status 200 and a JSON body that gives the version, so tests and later pages can check that the server is up.

#### Scenario: Health check
- **WHEN** an authenticated client requests `/healthz`
- **THEN** the response is 200 with `{"status": "ok", "version": "<version>"}`

### Requirement: Links to browse the archive
The home page SHALL link to the gallery, the folder view and the timeline.

#### Scenario: Browse links
- **WHEN** the user opens the home page
- **THEN** it links to `/gallery`, `/browse` and `/timeline`
