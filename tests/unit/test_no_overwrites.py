# SPDX-License-Identifier: Apache-2.0
"""Safety rule 3: no code path overwrites an archived object.

specs/quality-checks, "No code path overwrites archived objects" and "Only the bucket root
files are replaced". Every S3 write must carry ``IfNoneMatch="*"``, so S3 itself refuses to
replace an existing object. The S3 transfer helpers cannot carry that condition and are refused.
Any exception must be added to ALLOWED below by file and call, so it shows up in review.
``core/bucket_files.py`` may also write with ``IfMatch`` (replace the version it read): it
refuses every key but ``README.txt`` and ``icedepot.json``.
"""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "icedepot"

CONDITIONAL_WRITES = {"put_object", "complete_multipart_upload", "copy_object"}
REFUSED = {"upload_file", "upload_fileobj", "copy", "put"}

# (path relative to src/icedepot, method name)
ALLOWED: set[tuple[str, str]] = set()

# Files whose put_object may carry IfMatch instead of IfNoneMatch="*".
REPLACE_ON_VERSION = {"core/bucket_files.py"}


def _if_none_match_star(call: ast.Call) -> bool:
    return any(
        keyword.arg == "IfNoneMatch"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value == "*"
        for keyword in call.keywords
    )


def _if_match(call: ast.Call) -> bool:
    return any(keyword.arg == "IfMatch" for keyword in call.keywords)


def violations(source: str, rel: str) -> list[str]:
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        name = node.func.attr
        if (rel, name) in ALLOWED:
            continue
        replaces_version = name == "put_object" and rel in REPLACE_ON_VERSION and _if_match(node)
        if name in CONDITIONAL_WRITES and not _if_none_match_star(node) and not replaces_version:
            found.append(f"{rel}:{node.lineno} calls {name} without IfNoneMatch='*'")
        if name in REFUSED and not _is_local_call(node):
            found.append(f"{rel}:{node.lineno} calls {name}, which can overwrite objects")
    return found


def _is_local_call(call: ast.Call) -> bool:
    """``dict.copy()`` and similar calls without arguments write nothing to S3."""
    return isinstance(call.func, ast.Attribute) and call.func.attr == "copy" and not call.args


def test_every_s3_write_is_conditional() -> None:
    found: list[str] = []
    for path in sorted(SOURCE.rglob("*.py")):
        rel = path.relative_to(SOURCE).as_posix()
        found += violations(path.read_text(encoding="utf-8"), rel)
    assert not found, "\n".join(found)


def test_the_check_catches_unconditional_writes() -> None:
    planted = """
s3.put_object(Bucket=b, Key=k, Body=data)
s3.put_object(Bucket=b, Key=k, Body=data, IfNoneMatch="other")
client.complete_multipart_upload(Bucket=b, Key=k, UploadId=u, MultipartUpload=m)
s3.upload_file(path, b, k)
s3.upload_fileobj(handle, b, k)
s3.copy_object(Bucket=b, Key=k, CopySource=src)
bucket.Object(k).put(Body=data)
"""
    assert len(violations(planted, "planted.py")) == 7


def test_the_check_accepts_conditional_writes() -> None:
    fine = """
s3.put_object(Bucket=b, Key=k, Body=data, IfNoneMatch="*")
s3.complete_multipart_upload(Bucket=b, Key=k, IfNoneMatch="*")
values = mapping.copy()
"""
    assert violations(fine, "fine.py") == []


def test_if_match_is_accepted_only_in_bucket_files() -> None:
    replace = "s3.put_object(Bucket=b, Key=k, Body=data, IfMatch=etag)\n"
    assert violations(replace, "core/bucket_files.py") == []
    assert len(violations(replace, "core/storage.py")) == 1
    no_condition = "s3.put_object(Bucket=b, Key=k, Body=data)\n"
    assert len(violations(no_condition, "core/bucket_files.py")) == 1
