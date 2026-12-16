# SPDX-License-Identifier: Apache-2.0
"""Architecture rules that are checked, not only written down."""

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "src" / "icedepot" / "core"
FORBIDDEN = "icedepot.web"


def _package_of(path: Path) -> list[str]:
    """Package parts of a module file, e.g. core/sub/x.py -> ["icedepot", "core", "sub"]."""
    return ["icedepot", *path.relative_to(CORE.parent).parent.parts]


def _imported_modules(tree: ast.AST, package: list[str]) -> list[str]:
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                base = node.module or ""
            else:
                parent = package[: len(package) - (node.level - 1)]
                base = ".".join([*parent, node.module] if node.module else parent)
            # "from x import y" may import the module x.y, so check both.
            modules += [base, *(f"{base}.{alias.name}" for alias in node.names)]
    return modules


def _imports_web(path: Path) -> bool:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return any(
        name == FORBIDDEN or name.startswith(FORBIDDEN + ".")
        for name in _imported_modules(tree, _package_of(path))
    )


def test_core_has_no_web_imports() -> None:
    offenders = [
        str(path.relative_to(CORE.parents[1]))
        for path in sorted(CORE.rglob("*.py"))
        if _imports_web(path)
    ]
    assert not offenders, f"core must not import {FORBIDDEN}: {', '.join(offenders)}"
