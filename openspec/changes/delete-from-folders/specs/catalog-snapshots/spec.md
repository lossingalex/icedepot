# catalog-snapshots Specification (delta)

## ADDED Requirements

### Requirement: The manifest of a run cut off
When the base holds a batch only from object metadata, and its manifest is in the bucket now, the rebuild SHALL read that manifest too. Its object lines SHALL replace what was recovered for objects with the same content, with the name, the media and the thumbnails of the line. The other paths of such an object, and the place it was moved to, SHALL stay. The alias lines SHALL be added as those of any other manifest.

#### Scenario: Manifest written later
- **WHEN** computer B's run is cut off before its manifest, computer A merges and recovers `data/phone/n.txt`, and B then writes the manifest, which also says that `phone/copy.txt` is `data/family/x.txt`
- **THEN** A's next merge records `phone/copy.txt`, and deleting `family` on A keeps `data/family/x.txt`

### Requirement: Other paths of a recovered object
Objects that are in no manifest SHALL be recovered before the alias lines are added, so that a path another run recorded for such an object is kept. When S3 does not give the details of an object that an alias line names, the rebuild or merge SHALL stop and change nothing.

#### Scenario: Third computer
- **WHEN** `data/phone/n.txt` is in no manifest, and a manifest of another run names `work/n.txt` as another path of it
- **THEN** a rebuild records `data/phone/n.txt` with its other path `work/n.txt`

### Requirement: Paths recorded for other content
An alias line that holds a SHA-256 SHALL be left out when the object at its key has another one: the file it named was deleted, and the key was used again. The audit SHALL leave it out too.

#### Scenario: Key used again
- **WHEN** computer B, not synced since, records `phone/copy.txt` as another path of `data/family/x.txt` after computer A deleted that object, and A then archives another file at that key
- **THEN** no catalog lists `phone/copy.txt` as a path of the new file
