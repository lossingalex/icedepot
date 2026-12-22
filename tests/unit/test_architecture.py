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


ROOT = CORE.parents[2]
GPL_PACKAGES = ("pillow-heif", "pillow_heif", "imageio-ffmpeg", "imageio_ffmpeg")


def test_default_install_has_no_gpl_package() -> None:
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    required = " ".join(project["dependencies"]).lower()
    assert not [name for name in GPL_PACKAGES if name in required]
    # ffmpeg is only an opt-in extra; a bundled installer must leave it out.
    assert any("imageio-ffmpeg" in item for item in project["optional-dependencies"]["video"])


def _top_level_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in tree.body:  # module level only: a lazy import inside a function is allowed
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
    return found


def test_source_never_needs_a_gpl_package() -> None:
    source = ROOT / "src" / "icedepot"
    offenders = []
    for path in sorted(source.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "pillow_heif" in text:
            offenders.append(f"{path.name}: pillow_heif")
        if any(name.startswith("imageio_ffmpeg") for name in _top_level_imports(path)):
            offenders.append(f"{path.name}: imageio_ffmpeg at module level")
    assert not offenders, f"the default install must work without GPL packages: {offenders}"


def test_osxphotos_is_an_optional_macos_extra_imported_lazily() -> None:
    import tomllib

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "osxphotos" not in " ".join(project["dependencies"])
    [requirement] = project["optional-dependencies"]["apple-photos"]
    assert requirement.startswith("osxphotos") and "sys_platform == 'darwin'" in requirement
    offenders = [
        path.name
        for path in sorted((ROOT / "src" / "icedepot").rglob("*.py"))
        if any(name.startswith(("osxphotos", "photoscript")) for name in _top_level_imports(path))
    ]
    assert not offenders, f"osxphotos must only be imported inside functions: {offenders}"
