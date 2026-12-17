# Spec Delta

## Purpose

Defines the local catalog: the SQLite file that records what IceDepot has archived (objects, the other paths of the same content, and batches), where it lives, how its schema is versioned, and how it is read without being changed.

## ADDED Requirements

### Requirement: Catalog file in the app data folder
IceDepot SHALL keep its catalog in one SQLite file named `catalog.sqlite` in the app data folder (the folder set by `ICEDEPOT_DATA_DIR` when that variable is set). Opening the catalog for writing SHALL create the folder and the file when they do not exist.

#### Scenario: First use
- **WHEN** the catalog is opened for writing and no catalog file exists
- **THEN** `catalog.sqlite` is created in the app data folder with the current schema and no records

### Requirement: Schema version and upgrades
The catalog SHALL store its schema version in the file. Opening an older catalog for writing SHALL upgrade it to the current version in one transaction, keeping every record. A catalog whose version is newer than this IceDepot knows SHALL be refused with a message to update IceDepot, and the file SHALL NOT be changed.

#### Scenario: Catalog from a newer IceDepot
- **WHEN** the catalog file has a schema version higher than this IceDepot knows
- **THEN** opening it fails with a message that it was made by a newer IceDepot, and the file is unchanged

#### Scenario: Not a catalog
- **WHEN** `catalog.sqlite` is not an SQLite database
- **THEN** opening it fails with a message that names the file, and the file is unchanged

### Requirement: Read-only use
Opening the catalog read-only SHALL NOT create, upgrade or change the file. When no catalog file exists, a read-only catalog SHALL behave as an empty catalog. When the file has an older schema, a read-only catalog SHALL upgrade an in-memory copy only.

#### Scenario: Dry run with no catalog yet
- **WHEN** the catalog is opened read-only and no catalog file exists
- **THEN** it reports no archived objects, and no file or folder is created

#### Scenario: Writes are refused
- **WHEN** code tries to record an object in a catalog opened read-only
- **THEN** the write fails and the file is unchanged

### Requirement: Archived objects
The catalog SHALL record each archived object with its key, collection, relative path where the file was found (which differs from the key's path when the file was renamed to avoid an overwrite), size, SHA-256, modified time, storage class, S3 checksum, version ID, type, batch, source path, upload time and status (`uploading`, `verified` or `missing`). Keys SHALL be unique. The catalog SHALL find objects by key and by SHA-256.

#### Scenario: Look up by content
- **WHEN** an object with a given SHA-256 is recorded as verified
- **THEN** a lookup by that SHA-256 returns it, with its key

#### Scenario: Same key twice
- **WHEN** code records a second object with a key the catalog already holds
- **THEN** the write fails and the first record is unchanged

### Requirement: Aliases
The catalog SHALL record other paths where the content of an archived object was found, as aliases: the object, the collection, the relative path and the batch. The same path SHALL be recorded at most once per object. Looking up a collection and relative path SHALL return every object recorded there, as its own path or as an alias, because a path can hold different content over time.

#### Scenario: Path found through an alias
- **WHEN** `photos/b.jpg` is recorded as an alias of the object `data/photos/a.jpg`
- **THEN** looking up collection `photos` and path `b.jpg` returns that object

### Requirement: Batches
The catalog SHALL record each archive batch with its ID, source folder, collection, start and finish times, file count, total bytes and report.

#### Scenario: Batch recorded
- **WHEN** a batch is started for the folder `/Users/me/Pictures/x` and the collection `photos`
- **THEN** the catalog returns that batch by its ID with its source, collection and start time
