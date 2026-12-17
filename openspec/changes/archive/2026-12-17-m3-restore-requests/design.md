## Context

S3 Glacier Deep Archive objects cannot be read directly. A `RestoreObject` request with a tier (Bulk, up to 48 hours; Standard, up to 12 hours) and a number of days makes a temporary copy; `HeadObject` then returns a `Restore` header: `ongoing-request="true"` while it runs, `ongoing-request="false", expiry-date="..."` once the copy is ready. When the copy expires the header disappears. The setup stack already holds a function that receives `s3:ObjectRestore:Completed` events, reads `_restores/*.json` baskets (`{"basket": id, "keys": [...]}`) and publishes one email when every key of a basket is restored.

## Goals / Non-Goals

**Goals:** a basket filled from the catalog, an honest estimate before any paid request, requests that can resume after a failure, and status from S3 itself.

**Non-Goals:** download and SHA-256 check, free-download mode, share links, changes to the email function, restores of files from another computer's local baskets (their basket files are in the bucket; listing them comes with the download change).

## Decisions

1. **Own local file, not the catalog.** `restores.sqlite` in the app data folder, with `PRAGMA user_version` migrations like the catalog. Tables `baskets` (id, bucket, created and requested times, tier, days, ready-by) and `items` (basket, key, collection, path, size, SHA-256, state, times, error). One open basket per bucket (a unique partial index). Reason: catalog sync compares the catalog file by content and may replace it with another computer's copy.
2. **Basket id** `YYYYMMDDTHHMMSSZ-<6 hex>`, UTC: sorts by time, unique, readable in the email.
3. **Basket file first, then requests.** The file is written with `If-None-Match: *` before any `RestoreObject`, so the email function can match the first completion event. A run after a stop finds the file already there (412) and goes on.
4. **States** of an item: `basket` (not requested), `requested` (S3 accepted, or a restore was already in progress), `ready` (copy available, with its expiry; also when S3 says the object needs no restore), `expired` (was ready or past its expiry, now gone), `failed` (refused, with S3's reason). Requesting sends only `basket` and `failed` items.
5. **Answers of `RestoreObject`:** 202 requested; 200 already restored (the copy is kept for the new number of days) recorded as `ready`; `RestoreAlreadyInProgress` as `requested`; `InvalidObjectState` (not an archive storage class) as `ready` with no expiry; `NoSuchKey` and other errors as `failed`.
6. **A few at a time:** requests and status checks use a pool of 8 threads (boto3 clients are thread safe); the local file is written from the calling thread only.
7. **Estimate formula** (SPEC 11): GB x tier rate + files x tier request rate + GB x S3 Standard rate x days / 30 + files x GET rate + max(0, GB - free GB left) x internet rate. GB are decimal GB (errs high, as for uploads). The free allowance is the account-wide 100 GB per month; IceDepot cannot see other use of it, so the estimate says it assumes the whole allowance is unused.
8. **No bucket lock.** Requests change no archived object and the catalog is untouched, so the write lock of 8.1 is not taken.

## Risks / Trade-offs

- moto restores at once: in-progress states are tested with a stubbed `HeadObject` answer.
- The free 100 GB may already be used by other downloads: the estimate says so.
- The email function checks every key of a basket on each event; 1,000 keys is the limit chosen until the email change measures it.
