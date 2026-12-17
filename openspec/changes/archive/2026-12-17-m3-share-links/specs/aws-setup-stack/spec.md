## ADDED Requirements

### Requirement: Role session length
`IceDepotUser` SHALL allow sessions of up to 12 hours (`MaxSessionDuration` 43200), so a share link can last up to 12 hours on its own session. `IceDepotAdmin` SHALL keep a maximum of 1 hour. IceDepot SHALL ask for 1-hour sessions of `IceDepotUser` for all its other work.

#### Scenario: Session lengths
- **WHEN** the template's roles are read
- **THEN** `IceDepotUser` has `MaxSessionDuration` 43200 and `IceDepotAdmin` 3600
