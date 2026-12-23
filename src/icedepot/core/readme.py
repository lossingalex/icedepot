# SPDX-License-Identifier: Apache-2.0
"""``README.txt`` at the bucket root: how to get files back without IceDepot (SPEC 7, S6).

Written before an archive run changes the bucket. A README that IceDepot wrote with an older
text version is replaced; one without IceDepot's mark (the owner chose their own) is kept.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from icedepot.core import bucket_files, storage

VERSION = 2
META_README = "icedepot-readme"
CONTENT_TYPE = "text/plain; charset=utf-8"
PROJECT_URL = "https://github.com/lossingalex/icedepot"


class ReadmeError(Exception):
    """The README could not be checked or written. The message says why."""


class Outcome(Enum):
    WRITTEN = "written"
    UPDATED = "updated"
    UP_TO_DATE = "up to date"
    KEPT = "kept"


def text(bucket: str, region: str) -> str:
    """The README for this bucket: plain ASCII, lines under 100 characters."""
    return f"""\
IceDepot archive: how to get your files back
=============================================

Bucket: {bucket}
Region: {region}

This bucket holds an archive made with IceDepot, a free and open-source tool that copies
photos and files to Amazon S3 Glacier Deep Archive. You do NOT need IceDepot to get the
files back. Every archived file is a plain S3 object that keeps its original name and
folders. Anyone who can sign in to this AWS account can restore them with the AWS console.


WHAT IS WHERE
-------------
data/<collection>/<folders>/<file>
    The archived files, in the Glacier Deep Archive storage class. A collection is the name
    given to one archived folder, for example data/photos-2019/Holiday/IMG_4821.HEIC.
_thumbs/
    Small previews (WebP pictures, MP4 clips), named by the SHA-256 of the file they show.
_manifests/
    One list per archive run (gzip, one JSON line per file: key, size, SHA-256, modified
    time, photo and video details). Open with any gzip tool and a text editor.
_catalog/
    Copies of IceDepot's catalog (an SQLite database, gzip).
_restores/
    Lists of files asked to be restored together, used to send one email when they are ready.
_deletions/
    One record (JSON) each time files were deleted from the archive on purpose: their keys,
    sizes and SHA-256, and when. Rebuilding the catalog leaves these files out.
_moves/
    One record (gzip, JSON lines) each time files were sorted into another folder in
    IceDepot. This only changes where IceDepot shows them: the files themselves stay where
    they are under data/, so look for them there by the name and folder they came with.
icedepot.json
    Marks this bucket for IceDepot: bucket layout version, newest catalog copy, write lock.
README.txt
    This file.


GET ONE FILE BACK WITH THE AWS CONSOLE
--------------------------------------
Files in Glacier Deep Archive cannot be downloaded straight away. First ask S3 for a
temporary copy (a "restore"), wait, then download that copy.

1. Sign in to the AWS console at https://console.aws.amazon.com/ and open S3.
2. Open the bucket {bucket}, then the folder data/, and find the file.
   The search box finds names that start with what you type, inside the open folder.
3. Tick the box next to the file. Choose Actions, then Initiate restore.
4. Number of days: how long the temporary copy stays, for example 7.
5. Retrieval tier: choose Bulk retrieval (the cheapest, ready within 48 hours).
   Standard retrieval is ready within 12 hours and costs more.
6. Choose Initiate restore. The archived file is not changed.
7. Come back later and open the file. When "Restoration status" shows that the restore is
   completed, choose Download (or Open).

The temporary copy is removed after the number of days you chose. The archived file stays.


GET MANY FILES BACK WITH THE AWS COMMAND LINE
---------------------------------------------
With the AWS CLI (https://aws.amazon.com/cli/), signed in to this account. On Windows, write
each command on one line, without the backslashes:

  aws s3api restore-object --bucket {bucket} \\
      --key "data/<collection>/<path>" \\
      --restore-request '{{"Days":7,"GlacierJobParameters":{{"Tier":"Bulk"}}}}'

Once the restore is completed (up to 48 hours):

  aws s3 cp "s3://{bucket}/data/<collection>/<path>" .

For thousands of files, S3 Batch Operations can restore a whole list at once (see the AWS
documentation for "S3 Batch Operations restore").


COSTS
-----
Storing files here is cheap, but getting them back costs money: a fee per file and per GB
restored, and a fee per GB downloaded to the internet. Bulk retrieval is the cheapest tier.
Check the current prices on the Amazon S3 pricing page before you restore many files.


CHECK THAT A FILE IS INTACT
---------------------------
IceDepot records the SHA-256 of every file in its object metadata (icedepot-sha256, shown
under Metadata on the file's page) and in the manifests. Compare it with the downloaded file:

  macOS:    shasum -a 256 <file>
  Linux:    sha256sum <file>
  Windows:  certutil -hashfile <file> SHA256


PLEASE DO NOT
-------------
- Delete, rename or move objects under data/: they may be the only copy of these files.
- Change the storage class of objects under data/: it can cost much more.
- Edit icedepot.json by hand.

IceDepot's code and the bucket layout are published at {PROJECT_URL}
Bucket layout version: {storage.LAYOUT_VERSION}. README version: {VERSION}.
"""


def _version(found: bucket_files.RootFile) -> int | None:
    value = found.metadata.get(META_README)
    if value is None or not value.isdigit():
        return None
    return int(value)


def ensure(s3: Any, bucket: str, region: str) -> Outcome:
    """Write the README when it is missing or an older IceDepot README. Raises ReadmeError."""
    body = text(bucket, region).encode("ascii")
    metadata = {META_README: str(VERSION), storage.META_SCHEMA: storage.LAYOUT_VERSION}
    try:
        for _ in range(2):
            found = bucket_files.read(s3, bucket, bucket_files.README_KEY)
            if found is not None:
                version = _version(found)
                if version is None:
                    return Outcome.KEPT
                if version >= VERSION:
                    return Outcome.UP_TO_DATE
            try:
                bucket_files.write(
                    s3,
                    bucket,
                    bucket_files.README_KEY,
                    body,
                    content_type=CONTENT_TYPE,
                    metadata=metadata,
                    replacing=None if found is None else found.etag,
                )
            except bucket_files.Conflict:
                continue
            return Outcome.WRITTEN if found is None else Outcome.UPDATED
    except bucket_files.BucketFileError as error:
        raise ReadmeError(str(error)) from None
    raise ReadmeError("README.txt kept changing in the bucket; it was not written")
