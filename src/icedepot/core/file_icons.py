# SPDX-License-Identifier: Apache-2.0
"""The icon of a file with no thumbnail, by its type (specs/archive-browsing).

The browse pages show it in the tile of a file that has no thumbnail: a document, a
spreadsheet, a song, an archive... and one icon for every type IceDepot does not know. The
icons are SVG files of IceDepot's own in the web app's ``static/icons/`` folder.
"""

from __future__ import annotations

from pathlib import Path

from icedepot.core import media

UNKNOWN = "unknown"

# Icon name, then the extensions it stands for (lower case, with the dot).
_TYPES: dict[str, frozenset[str]] = {
    "photo": media.PHOTO_EXTENSIONS
    | frozenset(
        {".gif", ".bmp", ".svg", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf"}
    ),
    "video": media.VIDEO_EXTENSIONS
    | frozenset({".avi", ".mkv", ".wmv", ".mpg", ".mpeg", ".3gp", ".webm", ".mts", ".m2ts"}),
    "pdf": media.PDF_EXTENSIONS,
    "document": frozenset({".doc", ".docx", ".odt", ".rtf", ".pages", ".epub"}),
    "spreadsheet": frozenset({".xls", ".xlsx", ".ods", ".csv", ".tsv", ".numbers"}),
    "presentation": frozenset({".ppt", ".pptx", ".odp", ".key"}),
    "text": frozenset({".txt", ".md", ".log", ".json", ".xml", ".html", ".htm", ".ini", ".yaml"}),
    "audio": frozenset({".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".aif", ".aiff"}),
    "archive": frozenset({".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".dmg"}),
}
_BY_EXTENSION = {extension: icon for icon, found in _TYPES.items() for extension in found}

# The type in words, for a list of files.
_LABELS = {"pdf": "PDF", "archive": "Compressed", UNKNOWN: "File"}

# Every icon, each a file ``static/icons/<name>.svg`` (a test keeps the two in step).
ICONS = (*_TYPES, UNKNOWN)


def icon_for(name: str) -> str:
    """The icon of a file, by its name's extension: ``unknown`` for a type IceDepot does not
    know."""
    return _BY_EXTENSION.get(Path(name).suffix.lower(), UNKNOWN)


def label_for(name: str) -> str:
    """The type of a file in one word, by its name's extension: ``Photo``, ``PDF``, ``File``."""
    icon = icon_for(name)
    return _LABELS.get(icon, icon.capitalize())
