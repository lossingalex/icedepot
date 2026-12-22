## ADDED Requirements

### Requirement: osxphotos names are checked on macOS
The macOS workflow SHALL install the `apple-photos` extra and run a test that checks, in the installed osxphotos, every module, class, method, option field, parameter and attribute the Photos adapter uses. Elsewhere, and on macOS without the extra, the test SHALL be skipped. The test fakes of osxphotos SHALL offer only names that osxphotos has.

#### Scenario: Method renamed in osxphotos
- **WHEN** the adapter calls a method that the installed osxphotos does not have
- **THEN** the macOS workflow fails and names it
