# SPDX-License-Identifier: Apache-2.0
"""Every Python file carries the SPDX license line at the top."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPDX_LINE = "# SPDX-License-Identifier: Apache-2.0"


def _has_spdx_line(path: Path) -> bool:
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines and lines[0].startswith("#!"):
        lines = lines[1:]
    return bool(lines) and lines[0].strip() == SPDX_LINE


def test_every_python_file_has_spdx_line() -> None:
    files = sorted(p for folder in ("src", "tests") for p in (ROOT / folder).rglob("*.py"))
    assert files, "no Python files found"
    missing = [str(p.relative_to(ROOT)) for p in files if not _has_spdx_line(p)]
    assert not missing, f"missing '{SPDX_LINE}' at the top of: {', '.join(missing)}"
