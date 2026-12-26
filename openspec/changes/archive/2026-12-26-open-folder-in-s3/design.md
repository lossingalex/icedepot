# Design

## Where a folder is in S3

A file keeps its key for good: `data/`, the path it was archived to, its name. A move only changes where IceDepot shows it. So the S3 folder of a folder follows from the keys of the files shown in it, and never from its name alone:

1. Files whose key is below `data/<folder>/` are in the folder of the same name. The catalog may write a name in another Unicode form than the key, so both are compared in the form of the key (NFC).
2. The others are grouped: a folder that was moved as a whole is one S3 folder and not one for each folder in it. The end of the path that the place and the key have in common is taken off the key; files with the same rest were moved together. Several subfolders with the same rest are given as the S3 folder above them when most of the files in there are shown here, and one by one otherwise. A folder inside another one of the list is left out.

For each S3 folder the catalog also knows how many archived files are in it at all.

The button is a plain link only when there is one S3 folder, with the name of the folder shown, and all archived files in it are shown there. In every other case the list says what is different before the person goes there. So a link never leads to an empty place, and never to another place without saying so.

All of it comes from the catalog. Files that something else than IceDepot put in the bucket are not known.

## The address

`https://s3.console.aws.amazon.com/s3/buckets/<bucket>?region=<region>&prefix=<folder>/`, the address that `docs/aws-access.md` already gives for the bucket, with the folder as `prefix`. The region comes from the bucket's name. For a bucket with another name it is left out, and AWS finds it.

The console needs its own sign-in in the browser, which IceDepot cannot give or check. The IceDepot user sees the bucket there. With an AWS setup from before that right was added, the person updates the setup or switches to the role IceDepotUser. The page, the help and the guide say so.
