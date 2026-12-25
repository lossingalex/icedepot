# SPDX-License-Identifier: Apache-2.0
"""Safety rule 3: deleting from the bucket happens in known places only (specs/archive-delete).

Old catalog snapshots under ``_catalog/`` are pruned by core/snapshot.py. core/restore.py takes
away its own empty email markers under ``_restores/``. Everything else is removed only by
core/archive_delete.py, after the person confirms. Any new place that deletes from the bucket
must be added below, so it shows up in review.
"""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "icedepot"
DELETE_CALLS = {"delete_object", "delete_objects", "delete_bucket"}
ALLOWED = {
    ("core/snapshot.py", "delete_object"),
    ("core/restore.py", "delete_objects"),
    ("core/archive_delete.py", "delete_objects"),
}


def violations(source: str, rel: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in DELETE_CALLS
            and (rel, node.func.attr) not in ALLOWED
        ):
            found.append(f"{rel}:{node.lineno} calls .{node.func.attr}()")
    return found


def test_bucket_deletes_stay_in_known_places() -> None:
    found: list[str] = []
    for path in sorted(SOURCE.rglob("*.py")):
        rel = path.relative_to(SOURCE).as_posix()
        found += violations(path.read_text(encoding="utf-8"), rel)
    assert found == [], "\n".join(found)


def test_the_check_catches_a_new_delete() -> None:
    source = "s3.delete_object(Bucket='b', Key='data/a')\ns3.delete_objects(Bucket='b')\n"
    assert violations(source, "core/other.py") == [
        "core/other.py:1 calls .delete_object()",
        "core/other.py:2 calls .delete_objects()",
    ]
    assert violations(source, "core/snapshot.py") == ["core/snapshot.py:2 calls .delete_objects()"]


def test_the_delete_confirms_first() -> None:
    """core/archive_delete.py refuses before any AWS call when the person has not confirmed."""
    source = (SOURCE / "core" / "archive_delete.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for name in ("delete", "run"):
        [function] = [
            n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name
        ]
        body = [n for n in function.body if not isinstance(n, ast.Expr)]  # skip the docstring
        first = body[0]
        assert isinstance(first, ast.If), name
        assert ast.unparse(first.test) == "not confirmed", name
        assert isinstance(first.body[0], ast.Raise), name
