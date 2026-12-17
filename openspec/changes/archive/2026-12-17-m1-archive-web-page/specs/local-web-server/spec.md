# Spec Delta

## ADDED Requirements

### Requirement: CSRF token on forms
Every form that changes state SHALL carry a hidden CSRF token derived from the launch token, and the server SHALL reject with status 403 a POST whose form token is missing or wrong, even with a valid cookie.

#### Scenario: Form post with the token
- **WHEN** the archive page posts its form with the hidden token
- **THEN** the server accepts it

#### Scenario: Form post without the token
- **WHEN** a POST with the cookie but no form token reaches the server
- **THEN** the server answers 403 and does nothing
