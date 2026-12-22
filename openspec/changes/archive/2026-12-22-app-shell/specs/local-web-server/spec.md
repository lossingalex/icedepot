## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: Page for a tab without the session
When a browser asks for a page without a valid token, the 403 answer SHALL be a readable page that says the session is not open in this tab and how to open it, with no other IceDepot content. Its policy SHALL allow nothing but its own style block, by hash. Other programs SHALL get the same in plain text.

#### Scenario: Old tab
- **WHEN** the user reloads a tab from an earlier run in the browser
- **THEN** the page says that the session is not open here and names the terminal link and `icedepot service open`

#### Scenario: Not a browser
- **WHEN** a program that does not accept HTML asks without the token
- **THEN** it gets status 403 with plain text
