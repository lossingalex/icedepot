## Context

See proposal.md for why. `archive_delete.delete` loops over the planned files: `remove_every_version(original)`, then each thumbnail, then `cat.remove_object`, and any `DeleteError` or `CatalogError` stops the loop with the file not counted. `_delete_and_save` saves a snapshot only when `result.deleted` is not empty. `core/auth.py` gives each S3 call 2 attempts, so a single network error is enough.

## Goals / Non-Goals

**Goals:**
- At no point, whatever stops the run, is an original that may be gone still recorded as verified.
- The messages say which originals are gone.

**Non-Goals:**
- Retrying failed thumbnail deletes later on its own (the person can delete again or remove the key in the console; a leftover holds only a small picture of a deleted file).
- More attempts per S3 call (M1 audit L9).

## Decisions

1. **Mark missing first.** `cat.set_status(id, missing)` before the first S3 delete of a file. Missing is the safe state: the report never calls a missing file safe, and the archive plan uploads a missing file again to the same key (`plan._plan_one`). Alternative: remove the records first. Rejected: if the S3 delete then fails, the original is still archived but no catalog knows it until a rebuild, and the deletion record already names it.
2. **Put the earlier status back only when the original is intact.** When `remove_every_version` raises, a HEAD (everyday role) of the key decides: the catalog's SHA-256 and size, and the earlier status was verified, gives verified back; anything else (no current object, other content, HEAD failed) keeps missing and the message says the file may be partly deleted. A file already recorded missing stays missing.
3. **Records before thumbnails.** Once the original is gone, `remove_object` runs, then the thumbnails. A failed thumbnail goes into `DeleteResult.leftovers` (`key: reason`) and the loop goes on. A failed `remove_object` adds the file to `deleted`, sets `failed` to a text that says the original was removed and the record stays missing, and stops.
4. **`DeleteResult.changed`.** True once any catalog write happened (a status left missing, or a file deleted). `_delete_and_save` saves a snapshot when it is true. Ctrl+C (`KeyboardInterrupt`) is not caught inside `delete`: the status is already missing, and `run` releases the lock as before; the next sync uploads the local change.
5. **Look the plan up again.** The plan stores catalog ids, but the lock is free while the person confirms, and a sync then can replace the bucket's records with another computer's ids (`replace_bucket`). `as_recorded_now` runs first inside the lock: each file by key, same SHA-256 and size, else "the catalog changed since the plan" and nothing is written. Thumbnails another file now shares are kept.
5. **Messages.** CLI: `Deleted: <key>` per file, then the count, then `Left in the bucket (remove later): <key>: <reason>` lines, then the stop with its reason. Web: the done page says when thumbnails were left; the stopped page says the file may be partly deleted. Web texts stay fixed; details go to the log.

## Risks / Trade-offs

- [A Ctrl+C between marking missing and the S3 delete leaves an intact original recorded missing] → safe direction: the next archive re-uploads to the same key, finds the same content there and records it verified again; the delete can be run again.
- [One more catalog write and, on failure only, one more HEAD per file] → negligible next to S3 deletes.
