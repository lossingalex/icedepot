# share-links Specification

## Purpose

Defines share links: a time-limited web link, made from the command line or the local web page, to one restored archived file or to its preview, signed with its own session that can read only that file, ending by itself after 1 to 12 hours or sooner when the restored copy expires, and never stored.

## Requirements

### Requirement: What can be shared
IceDepot SHALL make a share link only for a verified archived file of the signed-in bucket, found in the catalog by its key. It SHALL share either the file itself (its object under `data/`) or its largest preview (video clip, photo preview, poster or grid thumbnail, in that order for its kind) under `_thumbs/`, never requesting a restore.

#### Scenario: Preview
- **WHEN** a link to the preview of a video is asked for
- **THEN** the link opens its preview clip under `_thumbs/`, with no restore

#### Scenario: Other bucket
- **WHEN** the key belongs to a file of another bucket than the signed-in one, or is not verified
- **THEN** no link is made

### Requirement: The file itself needs a restored copy
The file itself SHALL be shared only when HeadObject shows a finished restore with an expiry date, or a storage class other than `DEEP_ARCHIVE` and `GLACIER`. A file still in Deep Archive SHALL be refused with a message that says to restore it first or share its preview. A file whose restore is in progress SHALL be refused with a message that says so.

#### Scenario: Restored file
- **WHEN** a link is asked for a file whose restored copy is ready
- **THEN** a link to its object under `data/` is made

#### Scenario: Not restored
- **WHEN** a link is asked for a file in Deep Archive with no restore
- **THEN** no link is made and the message says to restore it first or share its preview

#### Scenario: Restore in progress
- **WHEN** a link is asked for a file whose restore is not finished
- **THEN** no link is made and the message says the file is still being restored

### Requirement: Link session
Each link SHALL be signed with its own session of the `IceDepotUser` role, made from the person's sign-in with `AssumeRole`, the session name `icedepot-share` and a session policy that allows only `s3:GetObject` on that one object, with the condition `aws:ResourceAccount` equal to the person's account. The link SHALL be an S3 presigned GET URL (Signature Version 4, regional virtual-hosted address). It SHALL carry no secret key, and IceDepot SHALL never store or log the link.

#### Scenario: One object only
- **WHEN** a link is made
- **THEN** its session was asked for with a session policy allowing `s3:GetObject` on that object only

#### Scenario: Not kept
- **WHEN** a link is made
- **THEN** it is shown once, and its text is not in the catalog, the bucket or the log

### Requirement: How long a link lasts
A link SHALL last the hours asked for, from 1 to 12 (default 12). Hours outside 1 to 12 SHALL be refused before signing in. When the role refuses a session that long (`ValidationError`, as for a role allowing 1-hour sessions or a sign-in that is itself a role session), IceDepot SHALL ask once more for 1 hour.

#### Scenario: One-hour role
- **WHEN** the role allows only 1-hour sessions
- **THEN** the link lasts 1 hour and the message says that updating the setup stack allows up to 12 hours

#### Scenario: Wrong hours
- **WHEN** 13 hours are asked for
- **THEN** nothing is asked of AWS and the message says 1 to 12 hours

### Requirement: Real end time
A link SHALL end at the earliest of: the hours asked for, the end of its session, and the expiry of the restored copy. IceDepot SHALL show that real end time in the computer's local time, and say why it is shorter than asked when it is. A restored copy that ends in under 5 minutes SHALL get no link.

#### Scenario: Restored copy ends first
- **WHEN** 12 hours are asked for and the restored copy expires in 2 hours
- **THEN** the link ends when the copy expires and the message says so

#### Scenario: Copy about to expire
- **WHEN** the restored copy expires in 2 minutes
- **THEN** no link is made and the message says to restore the file again

### Requirement: Download name and cost
A link to the file itself SHALL make the browser download it under its own file name; a link to a preview SHALL open it in the browser, named after the file and the variant. Non-ASCII file names SHALL be kept (RFC 6266 and RFC 5987). With every link IceDepot SHALL say that anyone with the link can download the file until it ends, and that downloads count toward the free 100 GB per month of data sent out of AWS, then cost about $0.09 per GB.

#### Scenario: Name kept
- **WHEN** a link to `Été à Nice.jpg` is opened
- **THEN** the download is named `Été à Nice.jpg`

### Requirement: Share page
The local web app SHALL serve `GET /share?id=<object id>` with the file's name and key and a form (CSRF token) to choose its preview (offered only when it has one) or the file itself, and 1 to 12 hours. The preview SHALL be chosen first unless the local restore records say the restored copy is ready. `POST /share` SHALL make the link and show it once with its end time, a Copy button and the cost reminder. Errors SHALL be shown as fixed texts, with their details in the server's log only.

#### Scenario: Make a link on the page
- **WHEN** the form is sent for a restored file
- **THEN** the page shows the link, when it ends and the cost reminder

#### Scenario: Error text
- **WHEN** the preview is missing from the bucket
- **THEN** the page says the file is not in the bucket signed in to, and the key and AWS details go to the log only

#### Scenario: Archived file with a preview
- **WHEN** the user shares a photo that is not restored
- **THEN** the preview is chosen, and the page says the file itself must be restored first

### Requirement: Share from the viewer
The viewer and the page of a file SHALL have a Share link. In the viewer the same form SHALL open over the file shown, with the same checks.

#### Scenario: Close the form
- **WHEN** the user makes a link in the viewer and closes the form
- **THEN** the viewer still shows the same file

### Requirement: The link is for the file shown
The form of the share page SHALL carry the key, SHA-256 and size of the file shown, and `POST /share` SHALL make a link only for that file while the catalog still records it with that content in the bucket signed in to. Otherwise no link SHALL be made and the page SHALL say so.

#### Scenario: Sync while the share page is open
- **WHEN** the share page shows `a.jpg`, a sync then gives its catalog id to `b.jpg`, and the form is sent
- **THEN** the link is for `a.jpg`, or no link is made when `a.jpg` is no longer recorded
