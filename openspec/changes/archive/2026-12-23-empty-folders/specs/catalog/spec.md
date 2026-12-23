## ADDED Requirements

### Requirement: Catalog version 7
Catalog version 7 SHALL record the folders the user made, per bucket, each as a collection and a path that is empty for a folder at the top. Upgrading a version 6 catalog SHALL keep every record, with no such folder. Replacing one bucket's records SHALL replace its folders too, and SHALL leave out a folder whose path is not usable.

#### Scenario: Upgrade from version 6
- **WHEN** a version 6 catalog is opened for writing
- **THEN** it is at version 7, every file shows where it did, and no empty folder is shown

#### Scenario: Planted folder
- **WHEN** an incoming catalog holds the folder `photos/../..`
- **THEN** the replaced records do not hold it
