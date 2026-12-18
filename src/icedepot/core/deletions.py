# SPDX-License-Identifier: Apache-2.0
"""Deletion records under ``_deletions/`` (specs/archive-delete).

Deleting from the archive writes one small JSON file per run, before anything is removed,
naming the deleted files. Manifests under ``_manifests/`` are never replaced, so they still
list those files: a catalog rebuild or merge reads the records and leaves a file out instead
of listing it as missing, when the bucket no longer holds it.
"""

from __future__ import annotations

import json
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

PREFIX = "_deletions/"
KIND = "icedepot-deletion"


def reason(error: Exception) -> str:
    """A short reason for an AWS error: its code, or the kind of error."""
    if isinstance(error, ClientError):
        return str(error.response.get("Error", {}).get("Code", "")) or "refused"
    return type(error).__name__


def deleted_keys(s3: Any, bucket: str) -> tuple[set[str], list[str]]:
    """The keys named in the bucket's deletion records, and the records that cannot be read."""
    keys: set[str] = set()
    problems: list[str] = []
    try:
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX)
        listed = [str(item["Key"]) for page in pages for item in page.get("Contents", [])]
    except (ClientError, BotoCoreError) as error:
        return keys, [f"{PREFIX}: cannot be listed ({reason(error)})"]
    for key in listed:
        try:
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            found = json.loads(body)
        except (ClientError, BotoCoreError) as error:
            problems.append(f"{key}: cannot be read ({reason(error)})")
            continue
        except ValueError:
            problems.append(f"{key}: not a valid deletion record")
            continue
        objects = found.get("objects") if isinstance(found, dict) else None
        if (
            not isinstance(found, dict)
            or found.get("kind") != KIND
            or not isinstance(objects, list)
        ):
            problems.append(f"{key}: not a valid deletion record")
            continue
        keys.update(
            str(entry["key"])
            for entry in objects
            if isinstance(entry, dict) and isinstance(entry.get("key"), str)
        )
    return keys, problems
