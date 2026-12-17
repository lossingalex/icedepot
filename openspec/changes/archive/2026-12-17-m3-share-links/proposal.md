## Why

M3 lists share links: a person wants to send a restored photo or video to family without making the bucket public or sending the file by hand (SPEC 4.4, "Share a restored file with family through a temporary link"). The links must end by themselves, and the app must show the real end time.

## What Changes

- New core module `share`: a time-limited link (S3 presigned GET URL) to one archived file of the signed-in bucket:
  - its original, only while its temporary restored copy is ready (or when it is in a storage class that can be read without a restore);
  - or its largest preview (video clip, photo preview, poster or grid thumbnail), which needs no restore.
- Each link is signed with its own `IceDepotUser` session, made for that link only (`AssumeRole` with a session policy that allows nothing but `s3:GetObject` on that one object of the person's own account). The URL carries that session's access key ID and session token, never a secret key; the session can read only that file and ends with the link.
- The link lasts 1 to 12 hours (default 12), cut short when the role or the sign-in allows only 1-hour sessions (stacks made before this change, or a sign-in that is itself a role session) or when the restored copy expires first. The real end time and the reason for a shorter link are shown. A restored copy that ends in under 5 minutes gets no link.
- Downloads open with the file's own name (Content-Disposition, non-ASCII names kept).
- `icedepot share KEY [--hours N] [--preview]` prints the link once, when it ends, and the download cost reminder.
- A share page in the local web app (`/share?id=<object id>`, `POST /share`), reached from a new Share button in the lightbox. The page shows fixed texts on errors; details go to the server log.
- Setup stack: `IceDepotUser` allows sessions of up to 12 hours (`MaxSessionDuration` 43200, was 3600). IceDepot still asks for 1-hour sessions for everything else. **Existing stacks need an update** (CloudFormation, Update, Replace the template, keep the parameters, tick the IAM box) to get 12-hour links; without it links last 1 hour.
- The link is never stored or logged, and nothing is written to the bucket or the catalog.
- SPEC 4.4 is updated in the same pull request: the link no longer ends with the sign-in session that made it, but with its own session (1 to 12 hours).

## Safety rules

- Rule 4 (no AWS secrets printed): a presigned URL always carries an access key ID and, for temporary credentials, a session token; it never carries a secret key, and neither can sign a new request without it. Using a link session limited to one object means the token in the URL can do nothing but read that file until the link ends. The secret key of the link session stays in the process and is never shown.
- Rules 2 and 3 hold: the change only reads (HeadObject, AssumeRole, signing).
- Rule 5 holds: the only network calls are to AWS (STS and S3).

## Capabilities

### New Capabilities

- `share-links`: what can be shared, the link session, how long a link lasts, the CLI output and the web page.

### Modified Capabilities

- `command-line`: the `share` command.
- `aws-setup-stack`: `IceDepotUser` session length.

## Impact

- Code: new `core/share.py`, `cli/main.py` (`share`), new `web/share.py` and `share.html`, `web/app.py`, lightbox template and script, setup template (`MaxSessionDuration`).
- Docs: `docs/SPEC.md` 4.4, README command list.
- No new dependency. No change to the catalog schema or the bucket layout.
