## ADDED Requirements

### Requirement: Snapshot columns are checked
A downloaded catalog snapshot whose tables do not have exactly the columns of the catalog schema SHALL be refused as unusable. Names read from a snapshot SHALL NOT become part of an SQL statement.

#### Scenario: Extra column
- **WHEN** a snapshot's objects table has a column IceDepot does not know
- **THEN** the snapshot is refused and the local catalog is unchanged
