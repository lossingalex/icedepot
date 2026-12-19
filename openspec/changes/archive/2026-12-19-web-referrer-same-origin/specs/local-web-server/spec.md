# Spec Delta

## MODIFIED Requirements

### Requirement: Origin check on state-changing requests
For any request other than GET, HEAD or OPTIONS, the server SHALL reject with status 403 a request whose Origin header is present and is not `http://127.0.0.1:<port>` or `http://localhost:<port>`, including the opaque origin `null`. The server SHALL send no CORS headers.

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
Every response SHALL include a strict Content Security Policy that allows only resources from the app itself (`default-src 'self'`, no inline scripts, `frame-ancestors 'none'`), plus `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin` and `Cache-Control: no-store` for pages. The referrer policy SHALL let the browser send the page's own origin on same-origin form posts, and SHALL send no referrer to any other origin.

#### Scenario: Any page
- **WHEN** the browser loads any page
- **THEN** the response carries the Content Security Policy and the other security headers

#### Scenario: Link to another site
- **WHEN** the user follows a link from an IceDepot page to another site
- **THEN** the browser sends no Referer header
