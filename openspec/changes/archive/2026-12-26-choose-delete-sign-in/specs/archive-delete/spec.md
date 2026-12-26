## MODIFIED Requirements

### Requirement: Admin role only
The deletes SHALL be made with the `IceDepotAdmin` role. IceDepot SHALL check that it can assume the role before asking for confirmation, and when AWS refuses it SHALL say how recent a sign-in with MFA is needed, as the person chose (specs/delete-sign-in). The everyday role SHALL remain unable to delete anything under `data/` or `_thumbs/`.

#### Scenario: No recent MFA
- **WHEN** AWS refuses the switch to `IceDepotAdmin`
- **THEN** IceDepot explains how recent a sign-in with MFA is needed for deleting, does not ask for confirmation, and deletes nothing
