# SPDX-License-Identifier: Apache-2.0
"""Safety rule 2: no code path deletes, moves, renames or trashes a file.

specs/quality-checks, "No code path deletes local files". The only exceptions are IceDepot's
own settings file, replaced in one step when saved, its own LaunchAgent file, removed
when the background service is uninstalled, the copies the Apple Photos import exported
into its own staging chunk folder, removed once verified in the archive, and the copies of
previews in its own preview cache, removed to keep the cache within its limit. Any new exception
must be added to ALLOWED below by file and call, so it shows up in review.
"""

import ast
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "src" / "icedepot"

FORBIDDEN_FUNCTIONS = {
    ("os", "remove"),
    ("os", "unlink"),
    ("os", "rmdir"),
    ("os", "removedirs"),
    ("os", "rename"),
    ("os", "renames"),
    ("os", "replace"),
    ("shutil", "rmtree"),
    ("shutil", "move"),
}
FORBIDDEN_METHODS = {"unlink", "rmdir", "rename", "replace"}
FORBIDDEN_MODULES = {"send2trash"}

# (path relative to src/icedepot, method name): replaces its own settings file, removes
# IceDepot's own LaunchAgent file when the background service is uninstalled, removes
# the verified copies (and then empty folders) of its own Photos staging chunk folder, and
# removes saved previews (and then empty folders) of its own preview cache.
ALLOWED = {
    ("core/config.py", "replace"),
    ("core/service.py", "unlink"),
    ("core/photos_import.py", "unlink"),
    ("core/photos_import.py", "rmdir"),
    ("core/preview_cache.py", "unlink"),
    ("core/preview_cache.py", "rmdir"),
}


def _module_aliases(tree: ast.AST) -> dict[str, str]:
    """Local names bound to os or shutil, such as `import shutil as sh`."""
    aliases = {"os": "os", "shutil": "shutil"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in {"os", "shutil"}:
                    aliases[alias.asname or alias.name] = alias.name
    return aliases


def _violations(path: Path, rel: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    aliases = _module_aliases(tree)
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names.append(node.module or "")
                if node.module in {"os", "shutil"}:
                    names += [f"{node.module}.{a.name}" for a in node.names]
            for name in names:
                if (
                    name.split(".")[0] in FORBIDDEN_MODULES
                    or tuple(name.split(".", 1)) in FORBIDDEN_FUNCTIONS
                ):
                    found.append(f"{rel}:{node.lineno} imports {name}")
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        attr = node.func.attr
        owner = node.func.value
        module = aliases.get(owner.id) if isinstance(owner, ast.Name) else None
        if module is not None and (module, attr) in FORBIDDEN_FUNCTIONS:
            found.append(f"{rel}:{node.lineno} calls {module}.{attr}")
        elif attr in FORBIDDEN_METHODS:
            # str.replace(old, new) has two arguments; Path.replace(target) has one.
            if attr == "replace" and len(node.args) >= 2:
                continue
            if (rel, attr) in ALLOWED:
                continue
            found.append(f"{rel}:{node.lineno} calls .{attr}()")
    return found


def test_source_calls_no_delete_move_or_trash_function() -> None:
    found: list[str] = []
    for path in sorted(SOURCE.rglob("*.py")):
        found += _violations(path, path.relative_to(SOURCE).as_posix())
    assert found == [], "\n".join(found)


def test_the_check_catches_deletes(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import os, shutil\n"
        "from pathlib import Path\n"
        "from os import remove\n"
        "import send2trash\n"
        "import shutil as sh\n"
        "os.remove('a')\n"
        "shutil.rmtree('b')\n"
        "Path('c').unlink()\n"
        "Path('d').replace('e')\n"
        "'text'.replace('a', 'b')\n"
        "sh.move('f', 'g')\n",
        encoding="utf-8",
    )
    found = _violations(sample, "sample.py")
    assert found == [
        "sample.py:3 imports os.remove",
        "sample.py:4 imports send2trash",
        "sample.py:6 calls os.remove",
        "sample.py:7 calls shutil.rmtree",
        "sample.py:8 calls .unlink()",
        "sample.py:9 calls .replace()",
        "sample.py:11 calls shutil.move",
    ]


def test_the_settings_file_is_an_exception() -> None:
    config = SOURCE / "core" / "config.py"
    found = _violations(config, "elsewhere.py")
    assert len(found) == 1
    assert found[0].endswith("calls .replace()")


def test_the_launch_agent_is_an_exception() -> None:
    found = _violations(SOURCE / "core" / "service.py", "elsewhere.py")
    assert found == [found[0]] and found[0].endswith("calls .unlink()")


def test_the_photos_staging_cleanup_is_an_exception() -> None:
    found = _violations(SOURCE / "core" / "photos_import.py", "elsewhere.py")
    assert sorted(line.rsplit(" ", 1)[1] for line in found) == [".rmdir()", ".unlink()"]


def test_the_preview_cache_is_the_last_exception() -> None:
    found = _violations(SOURCE / "core" / "preview_cache.py", "elsewhere.py")
    assert sorted(line.rsplit(" ", 1)[1] for line in found) == [".rmdir()", ".unlink()"]
    for rel in ("core/previews.py", "web/previews.py", "web/settings_page.py"):
        assert _violations(SOURCE / rel, "elsewhere.py") == []


def test_no_other_photos_file_deletes() -> None:
    for rel in ("cli/photos.py", "integrations/apple_photos.py"):
        assert _violations(SOURCE / rel, "elsewhere.py") == []
