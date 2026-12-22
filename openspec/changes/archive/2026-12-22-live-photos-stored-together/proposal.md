# A Live Photo's parts are stored together

## Why

IceDepot paired a photo with its short video by the paths in the catalog alone. Deleting a Live Photo deletes its video too, so a wrong path in the catalog could make another file go with the photo.

## What Changes

- A photo and a video are one Live Photo only when their keys in the bucket also have the same folder and the same name before the extension. A number added by the archive (`IMG_0001 (2).MOV`) is accepted to show the pair.
- A video is deleted with its photo only when the two keys are the same before the extension, with no number apart. Otherwise it stays archived as a file of its own.
- When the bucket holds a file to delete under another name than its recorded path, the plan says so and gives the key.

Records whose key does not match their path are not dropped from the catalog: an upload that was interrupted and finished later from another folder can have such a record, and dropping it would hide an archived file.

## Impact

- Specs: `archive-delete`, `archive-browsing`
- Code: `core/live_photos.py`, `core/archive_delete.py`, `core/plan.py` (`is_key_of`)
