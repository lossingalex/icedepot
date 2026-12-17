# SPDX-License-Identifier: Apache-2.0
"""The setup stack's bucket policy, read from the template, and a small evaluator for it.

moto does not evaluate policy conditions: with a Deny on ``s3:PutObject`` it refuses every
matching request, header or not. So the tests evaluate the policy here, the way S3 does for the
keys it uses (``Bool``, ``Null``, ``StringEquals``; resource wildcards). Only Deny statements
are evaluated: the policy grants nothing.
"""

from __future__ import annotations

import fnmatch
import json
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

from cfnlint.decode import decode

TEMPLATE = Path(str(files("icedepot") / "aws" / "icedepot-setup.yaml"))

# Operations authorized as s3:PutObject, and whether each creates the object
# (the s3:ObjectCreationOperation condition key).
PUT_OBJECT_OPERATIONS = {
    "PutObject": True,
    "CopyObject": True,
    "CompleteMultipartUpload": True,
    "CreateMultipartUpload": False,
    "UploadPart": False,
    "UploadPartCopy": False,
}


@dataclass(frozen=True)
class Request:
    """What S3 knows when it evaluates the policy for one call."""

    operation: str
    key: str
    if_none_match: str | None = None
    if_match: str | None = None

    @property
    def action(self) -> str:
        return "s3:PutObject" if self.operation in PUT_OBJECT_OPERATIONS else f"s3:{self.operation}"

    def context(self) -> dict[str, str]:
        values: dict[str, str] = {}
        if self.operation in PUT_OBJECT_OPERATIONS:
            values["s3:objectcreationoperation"] = str(
                PUT_OBJECT_OPERATIONS[self.operation]
            ).lower()
        if self.if_none_match is not None:
            values["s3:if-none-match"] = self.if_none_match
        if self.if_match is not None:
            values["s3:if-match"] = self.if_match
        return values


def _resolve(value: Any, bucket: str) -> str:
    if isinstance(value, dict) and "Fn::Sub" in value:
        return str(value["Fn::Sub"]).replace("${ArchiveBucket.Arn}", f"arn:aws:s3:::{bucket}")
    return str(value)


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def template_policy(bucket: str) -> dict[str, Any]:
    """The bucket policy document from the setup template, for ``bucket``."""
    decoded, matches = decode(str(TEMPLATE))
    assert not matches
    template = json.loads(json.dumps(decoded))
    document = template["Resources"]["ArchiveBucketPolicy"]["Properties"]["PolicyDocument"]
    statements = []
    for statement in document["Statement"]:
        resolved = dict(statement)
        resolved["Resource"] = [_resolve(r, bucket) for r in _as_list(statement["Resource"])]
        statements.append(resolved)
    return {"Version": document["Version"], "Statement": statements}


def _condition_holds(operator: str, values: dict[str, Any], context: dict[str, str]) -> bool:
    for key, expected in values.items():
        found = context.get(key.lower())
        wanted = [str(v).lower() for v in _as_list(expected)]
        if operator == "Null":
            if (found is None) != (wanted == ["true"]):
                return False
        elif operator in {"Bool", "StringEquals"}:
            if found is None or found.lower() not in wanted:
                return False
        else:
            raise AssertionError(f"the test evaluator does not know {operator}")
    return True


def denied(policy: dict[str, Any], bucket: str, request: Request) -> bool:
    """True when a Deny statement of ``policy`` matches ``request``."""
    arn = f"arn:aws:s3:::{bucket}/{request.key}"
    for statement in policy["Statement"]:
        if statement["Effect"] != "Deny":
            continue
        assert statement.get("Principal") == "*"
        if request.action not in _as_list(statement["Action"]):
            continue
        if not any(fnmatch.fnmatchcase(arn, r) for r in _as_list(statement["Resource"])):
            continue
        conditions = statement.get("Condition", {})
        if all(_condition_holds(op, vals, request.context()) for op, vals in conditions.items()):
            return True
    return False
