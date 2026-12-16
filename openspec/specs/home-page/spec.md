# home-page Specification

## Purpose

Defines the first page IceDepot serves: a home page that confirms the app runs, shows its version and status, and states the promise that it never deletes local files.

## Requirements

### Requirement: Home page content
The home page SHALL show the name IceDepot, the installed version, the status "pre-alpha: not connected to AWS yet", and the statement that IceDepot never deletes, moves or trashes local files.

#### Scenario: First start
- **WHEN** the user opens the launch URL
- **THEN** the home page shows IceDepot, its version, the pre-alpha status and the never-deletes-local-files statement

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
