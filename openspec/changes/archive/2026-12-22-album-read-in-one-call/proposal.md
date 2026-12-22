# Read the Photos album in one call

## Why

After each chunk, the Apple Photos import reads the album "IceDepot: archived" back to check that Photos took the new items. The library it used asked Photos about every item of the album, one by one. The album holds everything imported so far, so this step would get slower with each chunk of a large library. It would also fail when one item of the album no longer exists.

## What Changes

- The ids of the album's items are read with one call to Photos, whatever the size of the album.
- The `.AAE` file of an edited item was listed twice after its export, so the cleanup of the staging folder removed it and then reported it as kept, "not found". It is now listed once.

## Impact

- Specs: `apple-photos-import`
- Code: `integrations/apple_photos.py`. It calls `photoscript`, which osxphotos already installs: no new dependency. The macOS check of the names it uses covers this call too.
