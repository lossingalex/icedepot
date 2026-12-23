# SPDX-License-Identifier: Apache-2.0
"""PDF first-page thumbnails (core.pdf_page, through core.media) and file icons."""

from __future__ import annotations

import io
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from icedepot.core import cost, file_icons, media, pdf_page
from icedepot.core.plan import Action, ArchivePlan

STATIC = Path(media.__file__).parent.parent / "web" / "static" / "icons"
LINUX = media.Tools(system="linux")


def pdf(path: Path, size: tuple[int, int] = (1240, 1754), pages: int = 1) -> Path:
    """A PDF made by Pillow: ``pages`` pages of ``size`` points, the first one red."""
    path.parent.mkdir(parents=True, exist_ok=True)
    first = Image.new("RGB", size, "red")
    rest = [Image.new("RGB", size, "blue") for _ in range(pages - 1)]
    first.save(path, "PDF", save_all=True, append_images=rest, resolution=72)
    return path


def prepare(path: Path, **extra: object) -> media.Prepared:
    info = path.stat()
    return media.prepare(path, size=info.st_size, mtime_ns=info.st_mtime_ns, **extra)  # type: ignore[arg-type]


def picture(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


def test_pdf_gets_a_thumbnail_and_512_px_preview_of_its_first_page(tmp_path: Path) -> None:
    path = pdf(tmp_path / "in" / "letter.pdf", pages=3)
    before = sorted(p.name for p in path.parent.iterdir())
    prepared = prepare(path, tools=LINUX)
    assert prepared.problem == ""
    assert prepared.preview_problem == ""
    assert set(prepared.thumbnails) == {media.GRID, media.P512}
    grid = picture(prepared.thumbnails[media.GRID])
    preview = picture(prepared.thumbnails[media.P512])
    assert grid.format == preview.format == "WEBP"
    assert grid.size == (181, 256)
    assert preview.size == (362, 512)
    red, green, blue = preview.convert("RGB").getpixel((100, 100))  # the first page
    assert red > 200 and green < 60 and blue < 60
    assert prepared.media is not None
    assert prepared.media.kind == media.OTHER
    assert prepared.media.captured_from == media.FROM_FILE
    assert sorted(p.name for p in path.parent.iterdir()) == before  # nothing written beside it


def test_pdf_preview_follows_the_photo_choices(tmp_path: Path) -> None:
    path = pdf(tmp_path / "wide.pdf", (1754, 1240))
    larger = prepare(path, tools=LINUX, previews=media.Previews(photo_size=1024))
    assert set(larger.thumbnails) == {media.GRID, media.P1024}
    assert picture(larger.thumbnails[media.P1024]).size == (1024, 724)
    off = prepare(path, tools=LINUX, previews=media.Previews(photos=False))
    assert set(off.thumbnails) == {media.GRID}
    assert off.preview_problem == ""


def test_pdf_page_runs_in_its_own_isolated_process(tmp_path: Path) -> None:
    path = pdf(tmp_path / "a.pdf")
    seen: list[list[str]] = []

    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        seen.append(command)
        return subprocess.run(command, capture_output=True, timeout=timeout, check=False)  # noqa: S603

    prepare(path, tools=media.Tools(system="linux", run=run))
    assert seen == [
        [media.Tools(system="linux").python, "-I", "-m", "icedepot.core.pdf_page", str(path), "512"]
    ]


def test_damaged_pdf_is_archived_with_the_reason(tmp_path: Path) -> None:
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\nnot really a PDF")
    prepared = prepare(path, tools=LINUX)
    assert prepared.thumbnails == {}
    assert prepared.problem == "the PDF cannot be read"
    assert prepared.preview_problem == "the PDF cannot be read"
    assert prepared.media is not None


@pytest.mark.parametrize(
    ("outcome", "problem"),
    [
        (subprocess.CompletedProcess([], 4, b"", b""), "the PDF is protected by a password"),
        (subprocess.CompletedProcess([], 5, b"", b""), "the PDF has no page"),
        (subprocess.CompletedProcess([], -11, b"", b""), "the PDF page could not be drawn"),
        (subprocess.CompletedProcess([], 0, b"not a png", b""), "the PDF page cannot be read"),
        (subprocess.TimeoutExpired("python", 120), "took longer than 120 seconds"),
        (FileNotFoundError("python"), "the PDF page could not be drawn"),
    ],
)
def test_pdf_page_failures(
    tmp_path: Path, outcome: subprocess.CompletedProcess[bytes] | Exception, problem: str
) -> None:
    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    prepared = prepare(pdf(tmp_path / "a.pdf"), tools=media.Tools(system="linux", run=run))
    assert prepared.thumbnails == {}
    assert problem in prepared.problem


def test_pdf_page_main(tmp_path: Path, capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    good = pdf(tmp_path / "a.pdf", (600, 300))
    assert pdf_page.main([str(good), "512"]) == 0
    assert picture(capsysbinary.readouterr().out).size == (512, 256)
    broken = tmp_path / "b.pdf"
    broken.write_bytes(b"nothing")
    assert pdf_page.main([str(broken), "512"]) == pdf_page.UNREADABLE
    assert pdf_page.main([str(tmp_path / "missing.pdf"), "512"]) == pdf_page.UNREADABLE
    assert pdf_page.main([str(good)]) == pdf_page.USAGE
    assert pdf_page.main([str(good), "0"]) == pdf_page.USAGE
    assert pdf_page.main([str(good), "99999"]) == pdf_page.USAGE


def test_pdf_with_no_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def empty(path: str, size: int) -> bytes:
        raise ValueError("no page")

    monkeypatch.setattr(pdf_page, "first_page", empty)
    assert pdf_page.main([str(tmp_path / "a.pdf"), "512"]) == pdf_page.EMPTY


def test_other_files_still_get_no_thumbnail(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("text")
    assert prepare(path, tools=LINUX) == media.Prepared(media=None)
    assert media.has_thumbnail("a.PDF") and not media.has_thumbnail("a.docx")


# --- Estimate -----------------------------------------------------------------


def test_estimate_counts_pdf_thumbnails_and_previews(tmp_path: Path) -> None:
    from icedepot.core.plan import PlanEntry
    from icedepot.core.scanner import HashedFile, ScannedFile

    def entry(rel_path: str) -> PlanEntry:
        item = ScannedFile(rel_path, tmp_path / rel_path, 5, 1)
        return PlanEntry(HashedFile(item, "a" * 64, 5, 1), Action.UPLOAD, f"data/c/{rel_path}")

    prices = cost.prices_for("us-east-1")
    assert prices is not None
    only_pdf = cost.estimate(ArchivePlan("c", [entry("a.pdf")]), prices)
    assert (only_pdf.thumbnails, only_pdf.thumbnail_bytes) == (1, 50 * 1024)
    assert (only_pdf.previews, only_pdf.preview_bytes) == (1, 100 * 1024)
    assert only_pdf.preview_kinds == "512 px PDFs"
    both = cost.estimate(ArchivePlan("c", [entry("a.pdf"), entry("b.jpg")]), prices)
    assert both.preview_kinds == "512 px photos and PDFs"
    off = cost.estimate(
        ArchivePlan("c", [entry("a.pdf")]), prices, previews=media.Previews(photos=False)
    )
    assert (off.thumbnails, off.previews) == (1, 0)
    docs = cost.estimate(ArchivePlan("c", [entry("a.docx")]), prices)
    assert (docs.thumbnails, docs.previews) == (0, 0)


# --- Icons --------------------------------------------------------------------


def test_every_icon_has_its_svg_and_no_more() -> None:
    assert sorted(p.stem for p in STATIC.glob("*.svg")) == sorted(file_icons.ICONS)
    for name in file_icons.ICONS:
        text = (STATIC / f"{name}.svg").read_text()
        assert text.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
        assert "http" not in text.replace('xmlns="http://www.w3.org/2000/svg"', "")
        assert "<script" not in text and "href" not in text


@pytest.mark.parametrize(
    ("name", "icon"),
    [
        ("report.PDF", "pdf"),
        ("letter.docx", "document"),
        ("budget.xlsx", "spreadsheet"),
        ("talk.key", "presentation"),
        ("notes.txt", "text"),
        ("song.mp3", "audio"),
        ("backup.zip", "archive"),
        ("IMG_1.jpg", "photo"),
        ("raw.CR2", "photo"),
        ("film.mkv", "video"),
        ("clip.mp4", "video"),
        ("thing.xyz", file_icons.UNKNOWN),
        ("Makefile", file_icons.UNKNOWN),
    ],
)
def test_icon_by_type(name: str, icon: str) -> None:
    assert file_icons.icon_for(name) == icon


def test_types_in_words() -> None:
    names = ("a.JPG", "a.mov", "a.pdf", "a.docx", "a.zip", "a.mp3", "a.xyz", "Makefile")
    assert [file_icons.label_for(name) for name in names] == [
        *("Photo", "Video", "PDF", "Document", "Compressed", "Audio", "File", "File")
    ]
