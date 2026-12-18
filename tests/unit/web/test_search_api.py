# SPDX-License-Identifier: Apache-2.0
"""`GET /api/search`: specs/catalog-search. Temporary folders only, no AWS."""

from fastapi.testclient import TestClient

from icedepot.core import catalog
from tests.unit.test_cli_search import BUCKET, OTHER, fill


def test_search_from_the_page(authed: TestClient) -> None:
    fill()
    response = authed.get("/api/search", params={"q": "samui", "type": "video"})
    assert response.status_code == 200
    data = response.json()
    assert data["bucket"] == BUCKET
    assert data["total"] == 1
    assert data["items"][0]["path"] == "Samui 2019/IMG_0042.mp4"
    assert data["items"][0]["kind"] == "video"


def test_filters_paging_and_bucket(authed: TestClient) -> None:
    fill(OTHER)
    fill()
    response = authed.get(
        "/api/search",
        params=[
            ("type", "photo"),
            ("type", "video"),
            ("from", "2019-07-11"),
            ("to", "2019-07-12"),
            ("min_size", "1MB"),
            ("sort", "oldest"),
            ("limit", "1"),
            ("offset", "1"),
            ("bucket", OTHER),
        ],
    )
    assert response.status_code == 200
    data = response.json()
    assert (data["bucket"], data["total"], data["offset"], data["limit"]) == (OTHER, 2, 1, 1)
    assert [item["path"] for item in data["items"]] == ["Paris/IMG_0044.jpg"]


def test_wrong_value(authed: TestClient) -> None:
    fill()
    for params in ({"type": "song"}, {"limit": "many"}, {"min_size": "big"}):
        response = authed.get("/api/search", params=params)
        assert response.status_code == 400
        assert response.json()["error"]


def test_no_catalog_yet(authed: TestClient) -> None:
    response = authed.get("/api/search", params={"q": "beach"})
    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["bucket"] is None
    assert not catalog.catalog_path().exists()


def test_damaged_catalog(authed: TestClient) -> None:
    path = catalog.catalog_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a database" * 100)
    response = authed.get("/api/search")
    assert response.status_code == 500
    error = response.json()["error"]
    assert "terminal window" in error
    assert str(path) not in error


def test_no_launch_token(client: TestClient) -> None:
    fill()
    response = client.get("/api/search", params={"q": "samui"})
    assert response.status_code == 403
    assert "IMG_0042" not in response.text
