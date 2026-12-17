# Tasks

## 1. Catalog

- [x] 1.1 Catalog version 4: `bucket` and `region` on objects, keys unique per bucket, upgrade from the batch's bucket; verify upgrades from versions 1, 2 and 3 keep every record and foreign keys hold
- [x] 1.2 Bucket on every lookup (key, path, SHA-256, key prefix, objects without thumbnails) and on `add_object`; the bucket of the last archive

## 2. Plan, upload, report

- [x] 2.1 Plan for one bucket (already archived, duplicates, renames); verify with a second bucket and with no bucket
- [x] 2.2 Upload records objects in the batch's bucket and refuses a plan for another bucket
- [x] 2.3 Report only counts the current bucket; "archived in another bucket" reason; note names the bucket

## 3. Commands, page, rebuild

- [x] 3.1 `archive` and the page plan for the sign-in's bucket; the page refuses a plan for another bucket at upload
- [x] 3.2 `archive --dry-run` and a page plan before sign-in use the account of the last bucket in the local region; `report` uses the last bucket; both print it
- [x] 3.3 `rebuild-catalog` scopes objects, missing objects and thumbnails to the bucket it reads
- [x] 3.4 End-to-end test with moto: archive in one bucket, switch region, archive again uploads everything, report follows the current bucket

## 4. Checks

- [x] 4.1 `uv run poe check` and `openspec validate --all --strict`
