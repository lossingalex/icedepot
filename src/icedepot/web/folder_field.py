# SPDX-License-Identifier: Apache-2.0
"""The field for a folder of the archive, on the archive page and on the phone
(specs/archive-folders): what it suggests, and what it says below about the folder typed so far.

The page asks again at each change (``static/folder-field.js``). Only the local catalog is read.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from typing import Any

from icedepot.core import catalog, destination

log = logging.getLogger(__name__)

CHOSEN_LATER = "…"
NO_NAME = "name of the folder"  # next to the box, while no folder is chosen
MAX_TYPED = destination.MAX_PATH_BYTES + 1  # a longer path is refused, and still is once cut here


def folders_there(
    open_catalog: Callable[[], catalog.Catalog], under_review: Iterable[str] = ()
) -> dict[str, int]:
    """The folders of the last archived bucket with their number of files, and those where the
    folders ``under_review`` will go. Without the first when the catalog cannot be read."""
    found: dict[str, int] = {}
    try:
        with open_catalog() as cat:
            found = destination.known(cat, cat.last_bucket())
    except catalog.CatalogError as error:
        log.warning("The folders of the archive cannot be read: %s", error)
    for path in under_review:
        while path:
            found.setdefault(path, 0)
            path = path.rpartition("/")[0]
    return found


def shown(path: str) -> str:
    """``path`` as the page shows it, with room around the slashes. No name holds a slash."""
    return path.replace("/", " / ")


def files_text(count: int) -> str:
    return "1 file" if count == 1 else f"{count:,} files"


def _offer(found: destination.Preview, name: str | None) -> dict[str, Any] | None:
    """The other folder that was probably meant, with what to type and tick for it."""
    if not found.instead:
        return None
    choice = destination.choice_for(found.instead, name or "")
    text = (
        f"The name {found.into.rpartition('/')[2]} would come twice."
        if found.why == destination.TWICE
        else "Your archive has this folder with other capital letters, and they count."
    )
    return {
        "text": text,
        "button": f"Use {found.instead}",
        "typed": choice.typed,
        "keep": choice.keep_name,
    }


def line(folders: dict[str, int], choice: destination.Choice, name: str | None) -> dict[str, Any]:
    """What to say below the field. ``name`` is that of the chosen folder, None for none yet."""
    found = destination.preview(folders, choice, name)
    if found.problem:
        return {
            "problem": found.problem,
            "path": "",
            "shown": "",
            "new": False,
            "note": "",
            "offer": None,
        }
    if name is None and choice.keep_name:
        path = f"{found.into}/{CHOSEN_LATER}" if found.into else CHOSEN_LATER
        note = "At the end comes the name of the folder you choose."
        return {
            "problem": "",
            "path": path,
            "shown": shown(path),
            "new": False,
            "note": note,
            "offer": _offer(found, name),
        }
    if found.files is None:
        note = ""
    elif not found.files:
        note = "This folder has no files yet."
    else:
        note = f"This folder has {files_text(found.files)}. New ones are added, none is replaced."
    return {
        "problem": "",
        "path": found.into,
        "shown": shown(found.into),
        "new": found.files is None,
        "note": note,
        "offer": _offer(found, name),
    }


def answer(folders: dict[str, int], choice: destination.Choice, name: str | None) -> dict[str, Any]:
    """What the page's script gets: the line, and the folders to suggest."""
    paths, more = destination.suggest(folders, choice.typed)
    return {
        "name": name or "",
        "line": line(folders, choice, name),
        "folders": [{"path": path, "files": files_text(folders[path])} for path in paths],
        "more": f"{more:,} more, keep typing" if more else "",
    }
