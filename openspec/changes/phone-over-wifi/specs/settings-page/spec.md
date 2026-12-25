## ADDED Requirements

### Requirement: Your phone over Wi-Fi
The page SHALL have a switch for the access over Wi-Fi (specs/phone-access) and its password in plain text, filled in with a proposed one. While the access is on it SHALL show the address to open on the phone, the password, the devices that signed in and the wrong passwords counted, and every page SHALL show in the menu that it is on.

#### Scenario: Turn it on
- **WHEN** the user turns the access on
- **THEN** the page shows an address such as `http://192.168.1.20:4747` and the password to type on the phone

#### Scenario: A password that is too short
- **WHEN** the user turns it on with the password "abc"
- **THEN** the page says that 8 to 64 characters are needed, and the access stays off
