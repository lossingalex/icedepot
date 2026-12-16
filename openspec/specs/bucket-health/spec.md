# bucket-health Specification

## Purpose

Defines the bucket health check: which settings of the archive bucket IceDepot checks, how each result is reported, and where the person sees it.

## Requirements

### Requirement: Health checks
IceDepot SHALL check that the archive bucket exists in the expected region, that all four Block Public Access settings are on, that default encryption is on, that object ownership is "bucket owner enforced", that versioning is on, that the lifecycle rules from the setup stack are present, and that the restore notification is configured. The checks SHALL only read the bucket's configuration and SHALL never change it.

#### Scenario: Healthy bucket
- **WHEN** the bucket was created by the setup stack and is unchanged
- **THEN** every check reports OK

#### Scenario: Public access opened
- **WHEN** any Block Public Access setting is off
- **THEN** that check reports Problem, with one plain sentence on how to turn it back on

#### Scenario: Read only
- **WHEN** the checks run
- **THEN** IceDepot makes no call that changes the bucket or any object

### Requirement: Results
Each check SHALL report OK, Warning or Problem, with a short title and, unless OK, one plain sentence on what to do. A check that cannot run (for example access denied) SHALL report Warning and say why.

#### Scenario: Missing permission
- **WHEN** a check is denied by AWS
- **THEN** it reports Warning with the reason, and the other checks still run

### Requirement: Where results are shown
The home page and `icedepot status` SHALL show the health results. `icedepot status` SHALL exit with status 0 when no check reports Problem, and 1 otherwise.

#### Scenario: Status command
- **WHEN** the person runs `icedepot status` with a healthy bucket
- **THEN** every check is listed as OK and the exit status is 0
