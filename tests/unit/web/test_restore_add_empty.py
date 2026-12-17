# SPDX-License-Identifier: Apache-2.0
"""The restore basket's add route with nothing archived: specs/local-web-server.
A temporary catalog only."""

from __future__ import annotations

from tests.unit.web.test_restore_page import Page


def test_add_with_nothing_archived() -> None:
    page = Page()
    response = page.post("/restore/add", {"scope": "folder", "collection": "trip"})
    assert response.status_code == 400
    assert response.text == "Nothing is archived yet.\n"
