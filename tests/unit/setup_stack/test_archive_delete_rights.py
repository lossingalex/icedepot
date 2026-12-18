# SPDX-License-Identifier: Apache-2.0
"""Delete from the archive needs no template change (specs/archive-delete).

The everyday role writes the deletion record and can still delete nothing under ``data/`` or
``_thumbs/``; the MFA-guarded admin role lists and deletes every version; the bucket policy
denies none of the calls the delete makes.
"""

from __future__ import annotations

import fnmatch
import json
from typing import Any

import pytest
from cfnlint.decode import decode

from icedepot.core import archive_delete, storage
from tests.bucket_policy import TEMPLATE, Request, denied, template_policy

BUCKET = "icedepot-123456789012-us-east-1"


@pytest.fixture(scope="module")
def template() -> dict[str, Any]:
    decoded, matches = decode(str(TEMPLATE))
    assert not matches
    return json.loads(json.dumps(decoded))


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _resources(statement: dict[str, Any]) -> list[str]:
    found = []
    for resource in _list(statement["Resource"]):
        text = resource["Fn::Sub"] if isinstance(resource, dict) else resource
        found.append(
            text.replace("${AWS::Partition}", "aws").replace(
                "icedepot-${AWS::AccountId}-${AWS::Region}", BUCKET
            )
        )
    return found


def _rules(template: dict[str, Any], role: str) -> list[dict[str, Any]]:
    [policy] = template["Resources"][role]["Properties"]["Policies"]
    return list(policy["PolicyDocument"]["Statement"])


def _matches(pattern: str, arn: str) -> bool:
    return fnmatch.fnmatchcase(arn, pattern)


def allowed(template: dict[str, Any], role: str, action: str, key: str | None) -> bool:
    """Identity policy only: an Allow matches and no Deny does."""
    arn = f"arn:aws:s3:::{BUCKET}" if key is None else f"arn:aws:s3:::{BUCKET}/{key}"
    allow = deny = False
    for statement in _rules(template, role):
        if action not in _list(statement["Action"]):
            continue
        if not any(_matches(r, arn) for r in _resources(statement)):
            continue
        if statement["Effect"] == "Deny":
            deny = True
        else:
            allow = True
    return allow and not deny


THUMB = storage.thumbnail_key("ab" * 32, "s256")
RECORD = f"{archive_delete.DELETIONS_PREFIX}20261218T090000Z-abcdef.json"


@pytest.mark.parametrize("action", ["s3:DeleteObject", "s3:DeleteObjectVersion"])
@pytest.mark.parametrize("key", ["data/trips/a.jpg", THUMB, RECORD])
def test_admin_role_deletes_every_version(template: dict[str, Any], action: str, key: str) -> None:
    assert allowed(template, "AdminRole", action, key)


def test_admin_role_lists_versions(template: dict[str, Any]) -> None:
    assert allowed(template, "AdminRole", "s3:ListBucketVersions", None)


@pytest.mark.parametrize("action", ["s3:DeleteObject", "s3:DeleteObjectVersion"])
@pytest.mark.parametrize("key", ["data/trips/a.jpg", THUMB, RECORD, "_manifests/b.jsonl.gz"])
def test_everyday_role_still_cannot_delete(template: dict[str, Any], action: str, key: str) -> None:
    assert not allowed(template, "UserRole", action, key)


def test_everyday_role_writes_the_record(template: dict[str, Any]) -> None:
    assert allowed(template, "UserRole", "s3:PutObject", RECORD)


@pytest.mark.parametrize("operation", ["DeleteObject", "DeleteObjectVersion"])
@pytest.mark.parametrize("key", ["data/trips/a.jpg", THUMB])
def test_bucket_policy_allows_the_admin_delete(operation: str, key: str) -> None:
    assert not denied(template_policy(BUCKET), BUCKET, Request(operation, key))


def test_bucket_policy_allows_the_record_written_once() -> None:
    policy = template_policy(BUCKET)
    assert not denied(policy, BUCKET, Request("PutObject", RECORD, if_none_match="*"))
