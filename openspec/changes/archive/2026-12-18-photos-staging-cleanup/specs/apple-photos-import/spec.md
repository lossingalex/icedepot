## REMOVED Requirements

### Requirement: Staging copies are left to the user
**Reason**: The maintainer chose to let IceDepot remove its own verified staging copies, so the user does not have to delete each chunk folder by hand.
**Migration**: Use `--keep-staging` to keep the copies as before.

## ADDED Requirements

### Requirement: Verified staging copies are removed
After the album step, unless `--keep-staging` is given, the import SHALL remove from the chunk folder of this run the files it exported for the items whose every file is verified and unchanged in the archive (both files of a Live Photo), then the folders this leaves empty, and the chunk folder once empty. It SHALL keep every other file, list the kept copies with the reason, and say the originals stay in Photos.

#### Scenario: Whole chunk verified
- **WHEN** every exported item is verified
- **THEN** its copies and the empty chunk folder are removed, and the command says how many files it removed

#### Scenario: Half a Live Photo
- **WHEN** the still of a Live Photo is verified but its video is not
- **THEN** both files stay in the chunk folder and the command lists them as not verified

#### Scenario: Keep the copies
- **WHEN** the user runs the import with `--keep-staging`
- **THEN** every copy stays and the command says the user can delete the chunk folder

### Requirement: The cleanup stays in its own chunk folder
The cleanup SHALL remove nothing outside the chunk folder created by this run: not other chunk folders, not other files in the staging folder, not a file reached through a link or a path that leads outside the chunk folder. It SHALL refuse to remove anything in a folder inside a Photos library.

#### Scenario: Older chunk folder
- **WHEN** the staging folder holds an older chunk folder and a file of the user's
- **THEN** both are left as they are

#### Scenario: Link to another file
- **WHEN** an exported path in the chunk folder is a link to a file elsewhere
- **THEN** neither the link nor the file it points to is removed

### Requirement: Originals in Photos are never touched
The import SHALL never delete, move or change an item of the Photos library or its files. The only change it makes in Photos is adding archived items to the album "IceDepot: archived"; deleting them in Photos stays the user's step. The library interface the import uses SHALL offer no way to delete an item.

#### Scenario: After a cleanup
- **WHEN** a run removed the staging copies of its items
- **THEN** every item is still in the Photos library, and the archived ones are in the album
