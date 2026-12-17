## Why

M3 promises one readable email per restore basket when its files are ready (SPEC 5.3 step 4). The function in the setup stack today checks every file of a basket with HeadObject on each restore event: a basket of 1,000 files means a million HeadObject calls and runs past the function's time limit. It also never sends the email when part of a basket was already restored when asked (S3 sends no event for those files, and a file outside an archive storage class has no restore header), and its email says little more than "ready".

## What Changes

- The restore function in the setup stack keeps one "ready" marker per restored file and basket, `_restores/<basket-id>/ready/<SHA-256 of the key>` (empty, S3 Standard). On each `s3:ObjectRestore:Completed` event it lists the baskets without a `.sent` file (top level of `_restores/` only), reads each basket file once per warm function, writes the marker in every basket that holds the file, then lists that basket's markers. When every key has its marker, it writes `<basket-id>.sent` only if absent and publishes one summary. It never reads `data/` any more.
- The summary email: subject "IceDepot: your restored files are ready"; the number of files and their total size; for how many days AWS keeps the copies and the date (UTC) before which to download them, estimated from the first marker (S3 counts the days from the restore and rounds up to midnight UTC); where to download them in IceDepot; the first five file names and how many more.
- The app writes the markers itself for the files S3 answers as already restored (200) or not in an archive storage class (`InvalidObjectState`) when a basket is requested, because S3 sends no event for them. A failed marker write does not stop the request; the files still show as ready in IceDepot, and the basket gets no email.
- A basket whose files were all ready when asked gets no email: no event arrives, and IceDepot shows them as ready at once.
- Setup stack: the function's role loses its read access to `data/`; it may list, read and write `_restores/` and publish to the topic. The bucket's restore notification and the email subscription stay as they are.
- **Existing stacks need an update** (CloudFormation, Update, Replace the template, keep the parameters, tick the IAM box) to get the new function; until then they keep the old one, which still sends one email for a small basket whose files all came back from the archive.
- The email subscription: AWS emails the owner "AWS Notification - Subscription Confirmation" when the stack is created, and no restore email arrives until the owner clicks "Confirm subscription". This is the owner's own step; the setup guide already lists it and the docs now say so where the restore email is described.
- Cost: one marker PUT and two or three LISTs per restored file, about 1.5 US cents per 1,000 files, instead of one HeadObject per file of the basket on every event. SPEC 5.3 and 6 are updated in the same pull request.

## Safety rules

- Rule 3 holds: nothing under `data/` is written, and the function can no longer even read it.
- Rules 2, 4 and 5 hold: no local file is touched, no secret is involved, and the only calls are to AWS.
- Tests run the function from the template against moto; no real AWS and no real email.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `aws-setup-stack`: the restore notification requirement (markers, no access to `data/`, the summary's content).
- `restore-requests`: the request writes ready markers for files already restored.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml` (function code and role), `src/icedepot/core/restore.py` (markers at request time).
- Tests: `tests/unit/setup_stack/test_restore_function.py`, `test_template.py`, `tests/unit/core/test_restore.py`.
- Docs: `docs/aws-access.md`, `docs/SPEC.md` (5.3, 6), `README.md`, `CHANGELOG.md`.
