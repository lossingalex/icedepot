# catalog Specification

## Purpose

Defines the local catalog: the SQLite file that records what IceDepot has archived (objects, the other paths of the same content, and batches), where it lives, how its schema is versioned, and how it is read without being changed.

## Requirements

### Requirement: Catalog file in the app data folder
IceDepot SHALL keep its catalog in one SQLite file named `catalog.sqlite` in the app data folder (the folder set by `ICEDEPOT_DATA_DIR` when that variable is set), marked with IceDepot's SQLite application ID. Opening the catalog for writing SHALL create the folder and the file when they do not exist.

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

### Requirement: Errors never risk records
A message about a catalog that cannot be opened SHALL tell the user to move the file away only when the file is not an SQLite database, or is the database of another program. A catalog in use by another process, or one with a leftover journal from an IceDepot that stopped while writing, SHALL get its own message that says to keep the file where it is. Opening for writing SHALL recover a leftover journal.

#### Scenario: Catalog in use
- **WHEN** another process holds the catalog locked for longer than the wait time
- **THEN** opening it fails with a message that the catalog is in use, which does not say to move it

#### Scenario: Leftover journal, read-only
- **WHEN** the catalog has a leftover journal and is opened read-only
- **THEN** opening fails with a message about unfinished changes that says to keep both files where they are, and neither file is changed

#### Scenario: Leftover journal, writing
- **WHEN** the catalog has a leftover journal and is opened for writing
- **THEN** the unfinished changes are rolled back and every record from before them is kept

#### Scenario: Another program's database
- **WHEN** `catalog.sqlite` is an SQLite database marked with another program's application ID
- **THEN** opening it fails with a message that it is not an IceDepot catalog, and the file is unchanged

### Requirement: Read-only use
Opening the catalog read-only SHALL NOT create, upgrade or change the file. When no catalog file exists, a read-only catalog SHALL behave as an empty catalog. When the file has an older schema, a read-only catalog SHALL upgrade an in-memory copy only.

#### Scenario: Dry run with no catalog yet
- **WHEN** the catalog is opened read-only and no catalog file exists
- **THEN** it reports no archived objects, and no file or folder is created

#### Scenario: Writes are refused
- **WHEN** code tries to record an object in a catalog opened read-only
- **THEN** the write fails and the file is unchanged

### Requirement: Archived objects
The catalog SHALL record each archived object with its bucket and region, key, collection, relative path where the file was found (which differs from the key's path when the file was renamed to avoid an overwrite), size, SHA-256, modified time, storage class, S3 checksum, version ID, type, batch, source path, upload time and status (`uploading`, `verified` or `missing`). Keys SHALL be unique within a bucket.

#### Scenario: Look up by content
- **WHEN** an object with a given SHA-256 is recorded as verified in a bucket
- **THEN** a lookup by that SHA-256 in that bucket returns it, with its key

#### Scenario: Same key twice
- **WHEN** code records a second object with a key the catalog already holds in the same bucket
- **THEN** the write fails and the first record is unchanged

### Requirement: Aliases
The catalog SHALL record other paths where the content of an archived object was found, as aliases: the object, the collection, the relative path, the batch and the modified time of the file found there. The same path SHALL be recorded at most once per object. Looking up a collection and relative path SHALL return every object recorded there, as its own path or as an alias, because a path can hold different content over time.

#### Scenario: Path found through an alias
- **WHEN** `photos/b.jpg` is recorded as an alias of the object `data/photos/a.jpg`
- **THEN** looking up collection `photos` and path `b.jpg` returns that object

#### Scenario: Recorded time of an alias
- **WHEN** `photos/b.jpg` is recorded as an alias with the modified time of the file found there
- **THEN** looking up that path returns the object with that alias's modified time, not the object's own

### Requirement: Batches
The catalog SHALL record each archive batch with its ID, source folder, collection, bucket, start and finish times, file count, total bytes and report.

#### Scenario: Batch recorded
- **WHEN** a batch is started for the folder `/Users/me/Pictures/x`, the collection `photos` and the bucket `icedepot-123456789012-us-east-1`
- **THEN** the catalog returns that batch by its ID with its source, collection, bucket and start time

### Requirement: Catalog version 2
Catalog version 2 SHALL add the bucket to batches, the modified time to aliases, and the modified time last confirmed by hash to objects. Upgrading a version 1 catalog SHALL keep every record and leave those values empty on existing rows.

#### Scenario: Upgrade from version 1
- **WHEN** a version 1 catalog with one batch and one alias is opened for writing
- **THEN** it is at version 2, the batch and alias are still there, and their bucket and modified time are empty

### Requirement: Confirmed modified times
The catalog SHALL record a modified time confirmed by hash for a path of a verified object: it SHALL replace the alias's modified time for an alias, and SHALL set the object's last confirmed time for its own path without changing the modified time recorded at upload. Looking up the path SHALL return both times.

#### Scenario: Own path confirmed
- **WHEN** a new modified time is confirmed for the own path of `data/photos/a.jpg`
- **THEN** looking up `photos/a.jpg` returns the upload time and the confirmed time, and the object's upload time is unchanged

### Requirement: Catalog version 3
Catalog version 3 SHALL add a `media` table (object ID, kind `photo`, `video` or `other`, capture date, where the date came from, width, height, duration in seconds, camera, lens, latitude, longitude, place) and a `thumbs` table (object ID, variant, key, bytes). Upgrading a version 2 catalog SHALL keep every record; existing objects SHALL have no media or thumbnail rows.

#### Scenario: Upgrade from version 2
- **WHEN** a version 2 catalog with one verified object is opened for writing
- **THEN** it is at version 3, the object is still there, and it has no media or thumbnail rows

### Requirement: Media and thumbnail records
The catalog SHALL keep one media record per object and one thumbnail record per object and variant. Recording them again for the same object (and variant) SHALL replace the earlier record. Looking up an object SHALL return its media record and its thumbnails.

#### Scenario: Recorded twice
- **WHEN** the media record and the `s256` thumbnail of an object are recorded twice
- **THEN** the object has one media record and one `s256` thumbnail, with the later values

### Requirement: Catalog copies
IceDepot SHALL be able to copy the open catalog to bytes, and to a new file without replacing an existing file. It SHALL be able to open a catalog from bytes, with the same checks as a file (application ID, schema version) plus SQLite's integrity check, upgrading an older version in memory.

#### Scenario: Copy and open again
- **WHEN** a catalog with one object is copied to bytes and opened from those bytes
- **THEN** the opened catalog holds that object

#### Scenario: Bytes from another program
- **WHEN** bytes of an SQLite database with another application ID are opened as a catalog
- **THEN** opening fails with a message that it is not an IceDepot catalog

### Requirement: Replacing the catalog content
IceDepot SHALL be able to replace the whole content of the open catalog file with another catalog's content in one step, without moving, renaming or deleting any file.

#### Scenario: Content replaced
- **WHEN** the local catalog with one object is replaced by a catalog with two other objects
- **THEN** the local catalog file holds only those two objects

### Requirement: Objects belong to a bucket
The catalog SHALL find objects by key, path, SHA-256 and key prefix within one bucket only. The same key MAY be recorded once in each bucket. A lookup for no bucket SHALL find nothing.

#### Scenario: Other bucket
- **WHEN** an object is verified in the bucket `icedepot-123456789012-us-east-1`
- **THEN** a lookup by its SHA-256 or key in `icedepot-123456789012-eu-west-1` returns nothing

#### Scenario: Same key in another bucket
- **WHEN** `data/photos/a.jpg` is recorded in one bucket and then in another
- **THEN** both are recorded, each with its own bucket and region

### Requirement: Catalog version 4
Catalog version 4 SHALL add the bucket and the region to objects and make keys unique per bucket. Upgrading a version 3 catalog SHALL keep every object, alias, media and thumbnail record and give each object the bucket of its batch, with the region read from IceDepot's bucket name. An object whose batch has no bucket SHALL keep no bucket, and SHALL NOT count as archived in any bucket.

#### Scenario: Upgrade from version 3
- **WHEN** a version 3 catalog with a verified object whose batch was in the bucket `icedepot-123456789012-us-east-1` is opened for writing
- **THEN** it is at version 4, and the object, its alias, media and thumbnail are still there, with the bucket `icedepot-123456789012-us-east-1` and the region `us-east-1`

#### Scenario: Object from a version 1 batch
- **WHEN** a catalog upgraded from version 1 holds a verified object whose batch has no bucket
- **THEN** after the upgrade to version 4 the object has no bucket, and a lookup in any bucket does not return it

### Requirement: Bucket of the last archive
The catalog SHALL give the bucket of the most recently started batch that recorded one, or nothing when no batch did.

#### Scenario: Two buckets used
- **WHEN** a batch was started in the bucket `A` and a later batch in the bucket `B`
- **THEN** the bucket of the last archive is `B`

### Requirement: Catalog version 5
Catalog version 5 SHALL add a full-text search index with one entry per object: its own path (collection and relative path) and every alias path, its capture date, its type, its place, and its camera and lens. The index SHALL follow every insert, path change and delete of an object and every write to its aliases and media record, whichever code makes it. Upgrading a version 4 catalog SHALL keep every record and build the index from them in the same transaction.

#### Scenario: Upgrade from version 4
- **WHEN** a version 4 catalog with the verified object `data/photos/samui/IMG_1.jpg` is opened for writing
- **THEN** it is at version 5, the object is still there, and a search for `samui` finds it

#### Scenario: Alias added later
- **WHEN** `copies/beach.jpg` is recorded as an alias of an archived object
- **THEN** a search for `beach` finds that object

#### Scenario: Media recorded later
- **WHEN** the media record of an object is recorded with the camera `Canon EOS R6`
- **THEN** a search for `canon` finds that object

### Requirement: Replacing one bucket's records
IceDepot SHALL be able to replace only the records of one bucket in the open catalog with another catalog's records of that bucket, in one transaction: objects of that bucket with their aliases, media and thumbnails, and batches of that bucket no kept record uses. Records of other buckets, and objects with no bucket, SHALL be kept. A replaced object SHALL keep its id when that id is free, and get a new id otherwise.

#### Scenario: One bucket replaced
- **WHEN** the local catalog holds `a.jpg` in bucket `A` and `x.jpg` in bucket `X`, and its records of bucket `A` are replaced by a catalog holding `a.jpg` and `b.jpg` in `A` and `y.jpg` in `X`
- **THEN** the local catalog holds `a.jpg` and `b.jpg` in `A`, with their media and thumbnails, and `x.jpg` in `X`, and not `y.jpg`

### Requirement: One bucket's part of the catalog
IceDepot SHALL be able to copy the records of one bucket into a new in-memory catalog at the current schema version: that bucket's objects with their ids, aliases, media and thumbnails, and the batches of that bucket or used by those records. Two catalogs with the same records of that bucket SHALL give the same bytes, whatever other buckets they hold.

#### Scenario: Other bucket left out
- **WHEN** a catalog holding `a.jpg` in bucket `A` and `x.jpg` in bucket `X` is copied for bucket `A`
- **THEN** the copy holds `a.jpg` with its alias, media and thumbnail, and its batch, and nothing of bucket `X`

#### Scenario: Same bytes
- **WHEN** an object is added to bucket `X` in a catalog
- **THEN** the copy of that catalog for bucket `A` has the same bytes as before

### Requirement: Only standard thumbnail keys come in
When one bucket's records are replaced, a thumbnail record whose variant is not `s256`, `poster`, `p512`, `p1024`, `p1600`, `clip480-5s` or `clip480`, or whose key is not `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>` of its object, SHALL NOT be kept. Each one left out SHALL be reported with its object's key, the variant and the recorded key, and the sync or rebuild that replaced the records SHALL show it as a warning.

#### Scenario: Planted thumbnail key
- **WHEN** an incoming catalog records `data/photos/b.jpg` as the `s256` of `a.jpg`
- **THEN** the replaced records keep `a.jpg` and its other thumbnails, not that record, and the sync lists it as a warning

#### Scenario: Mixed preview sizes come in
- **WHEN** an incoming catalog records `p1600`, `p512` and `clip480-5s` previews at their standard keys
- **THEN** the replaced records keep all of them

### Requirement: Catalog version 6
Catalog version 6 SHALL record for each object the place where it is shown, a collection and a path, apart from the ones it was archived from, and none for an object that was never moved. It SHALL record the names of the move records followed, per bucket. The search index SHALL hold both places. Upgrading a version 5 catalog SHALL keep every record, with no object moved. Archiving a file again under a key SHALL show it where it is archived.

#### Scenario: Upgrade from version 5
- **WHEN** a version 5 catalog with the verified object `data/photos/samui/IMG_1.jpg` is opened for writing
- **THEN** it is at version 6, and the object shows at `photos/samui/IMG_1.jpg`

### Requirement: Only usable places come in
When one bucket's records are replaced by another catalog's, a place shown that is not a usable path (an empty, `.` or `..` part, a NUL character, or over 1,024 bytes) SHALL NOT be kept: the object SHALL show where it was archived from.

#### Scenario: Planted place
- **WHEN** an incoming catalog shows `data/photos/a.jpg` at `photos/../../a.jpg`
- **THEN** the replaced records show it at `photos/a.jpg`

### Requirement: Catalog version 7
Catalog version 7 SHALL record the folders the user made, per bucket, each as a collection and a path that is empty for a folder at the top. Upgrading a version 6 catalog SHALL keep every record, with no such folder. Replacing one bucket's records SHALL replace its folders too, and SHALL leave out a folder whose path is not usable.

#### Scenario: Upgrade from version 6
- **WHEN** a version 6 catalog is opened for writing
- **THEN** it is at version 7, every file shows where it did, and no empty folder is shown

#### Scenario: Planted folder
- **WHEN** an incoming catalog holds the folder `photos/../..`
- **THEN** the replaced records do not hold it
