## Context

See proposal.md for why. Today `archive_delete.plan` copies `cat.thumbs_for(obj.id)` keys into the plan and `delete` removes every version of each through IceDepotAdmin, which may delete anything in the bucket. The `thumbs` table accepts any key. `previews.py` and `share.py` already refuse a recorded key that differs from `storage.thumbnail_key(sha, variant)`. Rows reach the catalog from this computer's archive runs (always standard keys), and from the bucket through `Catalog.replace_bucket` (sync download, sync merge, `rebuild-catalog`) and `rebuild._Builder` (manifest lines and `_thumbs/` listing).

## Goals / Non-Goals

**Goals:**
- No planted row, from any source, can make a delete remove a key other than the chosen `data/` key and the standard `_thumbs/` keys of its own content.
- Bad rows are dropped where they come in, and the person is told.

**Non-Goals:**
- The order of deletes and catalog updates when a delete stops part way (audit M2, its own change).
- Refusing non-standard keys in `Catalog.add_thumb` itself: many tests and fixtures record short keys, and the gallery and share paths already refuse them at use. The checks sit at the entry points from the bucket and at the one place that deletes.
- Protecting `_thumbs/` from a stolen everyday sign-in (it can still replace pictures there, as `docs/aws-access.md` says).

## Decisions

1. **One key check in `storage`.** `storage.is_thumbnail_key(sha256, variant, key)` is true only when `variant` is one of `media.VARIANTS` and `key == thumbnail_key(sha256, variant)`. The plan, `replace_bucket` and the rebuild all use it. Alternative: a regex per caller (the rebuild has one today that does not tie the prefix to the SHA-256 or the extension to the variant); one function keeps them in step.
2. **The plan derives keys; the delete re-checks.** `plan` puts `thumbnail_key(sha, variant)` in `Planned.thumbs` for each valid recorded variant and the rest in a new `Planned.refused`. `delete` checks again before anything is written (`data/` prefix, `_thumbs/<sha[0:2]>/<sha>/` prefix), so a `DeletePlan` built any other way is still safe.
3. **HEAD before the record.** For every item, `storage.head` with the everyday client before the deletion record is written. A current object must have the catalog's `icedepot-sha256` and size; no current object is accepted (a file recorded as missing, or already gone: the delete removes what versions are left and the records). Any mismatch, a missing `icedepot-sha256`, or a failed HEAD stops the whole run with nothing written. Doing all checks up front, not per file, keeps "nothing deleted" true for every check failure. Cost: one HEAD per file, free of retrieval charges in Deep Archive.
4. **`replace_bucket` filters and returns.** Before inserting, incoming thumbs rows are checked against their incoming object's SHA-256; bad ones are left out, and `replace_bucket` returns their descriptions (`<object key>: <variant> <key>`). `sync._download` and `sync._merge` add them to `SyncResult.warnings`; `rebuild-catalog` prints them. A caller that ignores the return value is still safe.
5. **Rebuild.** `_object` skips manifest thumbs entries that fail the check and lists them as problems; `_thumbnails` records a listed `_thumbs/` object only at its standard key.

## Risks / Trade-offs

- [A catalog made by an older IceDepot with another key layout loses those rows] → the layout has been the same since thumbnails were added (PR 18); the gallery already refused other keys.
- [HEAD fails offline] → the delete needs the network anyway; the message says the file could not be checked and nothing was deleted.
- [A row planted before this fix is already in the local catalog] → the plan derives keys from the content, so it is never deleted, and the plan names it.
