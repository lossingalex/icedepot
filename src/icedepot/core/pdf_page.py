# SPDX-License-Identifier: Apache-2.0
"""The first page of a PDF as a PNG picture, for its thumbnail (SPEC 4.2).

``media`` runs this module as a separate process (``python -I -m icedepot.core.pdf_page PATH
SIZE``) with a time limit, so a damaged or hostile PDF can at worst end that process, never the
archive run. It reads the file only and writes the PNG to standard output: nothing is written
to disk and no network call is made (PDFium, through pypdfium2, has none, and runs no
JavaScript here).
"""

from __future__ import annotations

import io
import sys

import pypdfium2
from PIL import Image

# Exit statuses the parent reads as reasons.
UNREADABLE = 3
PROTECTED = 4
EMPTY = 5
USAGE = 2


def first_page(path: str, size: int) -> bytes:
    """The first page, at most ``size`` pixels on its longer side, upright as it is shown, on
    white, as PNG bytes. Raises ``pypdfium2.PdfiumError`` for a PDF that cannot be read and
    ValueError for one with no page."""
    document = pypdfium2.PdfDocument(path)
    try:
        if len(document) == 0:
            raise ValueError("no page")
        page = document[0]
        try:
            width, height = page.get_size()
            longest = max(width, height)
            if not longest > 0:
                raise ValueError("no page")
            # The page's own rotation is applied by PDFium; the longer side stays the same.
            bitmap = page.render(scale=size / longest, may_draw_forms=False)
            image: Image.Image = bitmap.to_pil()
            image.thumbnail((size, size))
            out = io.BytesIO()
            image.convert("RGB").save(out, "PNG")
            return out.getvalue()
        finally:
            page.close()
    finally:
        document.close()


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not argv[1].isdigit() or not 0 < int(argv[1]) <= 4096:
        return USAGE
    try:
        data = first_page(argv[0], int(argv[1]))
    except pypdfium2.PdfiumError as error:
        return PROTECTED if "password" in str(error).lower() else UNREADABLE
    except ValueError:
        return EMPTY
    except Exception:
        return UNREADABLE
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":  # pragma: no cover - run as a separate process by media
    sys.exit(main(sys.argv[1:]))
