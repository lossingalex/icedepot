## MODIFIED Requirements

### Requirement: Dependency audit and license check
CI SHALL fail when a locked dependency has a known vulnerability, or when a runtime dependency has a license that is not compatible with Apache-2.0. The only vulnerabilities let through SHALL be ones the maintainer allowed by name, for a dependency with no fixed version, in code IceDepot does not use; the workflow SHALL say why and when to remove each one.

#### Scenario: Vulnerable dependency
- **WHEN** pip-audit reports a known vulnerability in a locked dependency
- **THEN** the CI run fails and names the package and advisory

#### Scenario: Allowed advisory
- **WHEN** the only advisory found is one the workflow names as allowed
- **THEN** the audit passes, and any other advisory for the same package still fails it

#### Scenario: Incompatible license
- **WHEN** a runtime dependency is licensed under GPL or AGPL
- **THEN** the CI run fails and names the package and license
