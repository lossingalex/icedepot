# Tasks

## 1. Core

- [x] 1.1 `catalog`: `bucket_copy` (one bucket's rows in a new in-memory catalog, same bytes for the same content), `bucket_image`, `replace_bucket` (one transaction, other buckets kept, ids kept where free), object count per bucket
- [x] 1.2 `snapshot.save` saves the bucket's part only
- [x] 1.3 `sync`: digest and emptiness per bucket, download and merge replace the bucket's rows, `save_under_lock` (lost lock check, merge first when the bucket's catalog is not the one in the sync record)
- [x] 1.4 `archive_job`: sync before planning when signed in; snapshot through `save_under_lock`

## 2. Command line

- [x] 2.1 Archive, "nothing to upload" and `icedepot snapshot` save through `save_under_lock` and print a merge
- [x] 2.2 `rebuild-catalog` replaces the rebuilt bucket's rows only

## 3. Tests

- [x] 3.1 Audit scenario in moto: computers one and two synced, one archives `b1`, two archives `b2`, both sync: both catalogs hold `seed`, `b1` and `b2`
- [x] 3.2 Same scenario through the archive job (page) and the CLI
- [x] 3.3 Two buckets on one computer: a sync or rebuild in one keeps the other's rows, and a snapshot holds only its bucket
- [x] 3.4 Lost lock: no snapshot, a warning
- [x] 3.5 Catalog tests for `bucket_copy` and `replace_bucket`
