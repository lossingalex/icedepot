# Proposal

## Why

To look at a folder in the AWS console, the person has to find the bucket and then go down folder by folder. And a folder that was moved in IceDepot is somewhere else in S3, which is easy to get lost in.

## What Changes

- The page of a folder gets **Open in S3**: a link that opens the folder in the AWS console, in a new tab.
- When the files of the folder are elsewhere in S3, because they were moved in IceDepot, the button opens a small list first. It says so, and has a link to each S3 folder that holds them, with the number of files.
- The same list shows when the S3 folder also holds files that IceDepot shows in another folder.
- An empty folder has no button: S3 holds nothing for it.
- `icedepot folders FOLDER --s3` prints the same S3 folders and links.
- The help and the guide say how to sign in there, and to only look: IceDepot does not learn of changes made in the console.

## Impact

- New: `core/s3_folders.py`. Changed: `web/browse.py`, the header of a folder, `cli/main.py`, the guide.
- The address is a plain link: IceDepot makes no request to AWS for it, and none reads the bucket. Nothing is changed in S3.
- No new dependency.
