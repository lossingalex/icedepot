## MODIFIED Requirements

### Requirement: Localhost only
The server of the computer's own pages SHALL listen on 127.0.0.1 only, on a random free port unless the user chose one, and SHALL never listen on other interfaces. Only the separate server for a phone (specs/phone-access) SHALL listen on an address of the home network, and only while the user has turned it on.

#### Scenario: Other machines
- **WHEN** another machine on the same network tries to connect to the server's port on the computer's network address, and the access over Wi-Fi is off
- **THEN** the connection is refused, because the server listens on 127.0.0.1 only

#### Scenario: Other machines with the access on
- **WHEN** the access over Wi-Fi is on and another machine asks for a page of the computer, such as `/settings`, with or without a password
- **THEN** it gets no such page
