# SPDX-License-Identifier: Apache-2.0
"""Folder pages and the viewer (specs/archive-browsing, specs/home-page).

The catalog is a temporary file; no AWS call is made.
"""

from __future__ import annotations

import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from icedepot.core import catalog, s3_folders
from tests.browse_fixtures import BUCKET, COLLECTION, add, many_rows, sample
from tests.unit.web.test_shell import own


@pytest.fixture
def shas() -> dict[str, str]:
    with catalog.open_catalog() as cat:
        return sample(cat)


def no_aws(monkeypatch: pytest.MonkeyPatch) -> None:
    import boto3

    def fail(*_: object, **__: object) -> None:
        pytest.fail("AWS was reached")

    monkeypatch.setattr(boto3, "client", fail)
    monkeypatch.setattr(boto3.Session, "client", fail)


def test_empty_catalog(authed: TestClient) -> None:
    for path in ("/browse", "/library"):
        response = authed.get(path)
        assert response.status_code == 200
        assert "Nothing is archived yet" in response.text
        assert 'href="/archive"' in response.text


def test_collections_page(
    authed: TestClient, shas: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    no_aws(monkeypatch)
    text = authed.get("/browse").text
    assert f'href="/browse?collection={COLLECTION}"' in text
    assert "4 files, 8.0 KB" in text
    assert f'<img src="/previews/{shas["clip.mp4"]}/s256" alt=""' in text  # its newest picture


def test_folder_page(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(authed.get(f"/browse?collection={COLLECTION}").text)
    assert 'href="/browse?collection=photos-2019&path=Koh+Samui"' in text
    assert "<strong>Koh Samui</strong>" in text
    assert "2 files, 3.0 KB" in text
    assert "<p>4 files, 1 folder, 8.0 KB</p>" in text
    assert f'<img src="/previews/{shas["Koh Samui/beach/IMG_2.jpg"]}/s256" alt=""' in text
    clip = shas["clip.mp4"]
    assert f'src="/previews/{clip}/s256"' in text
    assert f'data-still="/previews/{clip}/poster"' in text
    assert len(re.findall(r'<a href="/file\?id=\d+" data-view', text)) == 2
    assert f'data-clip="/previews/{clip}/clip480"' in text
    # A file with no preview stored shows the icon of its type, with its name.
    assert 'data-icon="/static/icons/text.svg"' in text
    assert (
        '<span class="placeholder icon">'
        '<img src="/static/icons/text.svg" alt="notes.txt" width="64" height="64"></span>'
    ) in text
    assert authed.get("/static/icons/text.svg").headers["content-type"] == "image/svg+xml"
    assert '<script src="/static/viewer.js" defer></script>' in text


def test_nested_folder_and_parents(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(authed.get("/browse?collection=photos-2019&path=Koh+Samui").text)
    photo = shas["Koh Samui/IMG_1.jpg"]
    assert f'data-still="/previews/{photo}/p1600"' in text
    assert 'href="/browse?collection=photos-2019&path=Koh+Samui%2Fbeach"' in text
    assert "<h1>Koh Samui</h1>" in text
    beach = unescape(authed.get("/browse?collection=photos-2019&path=Koh+Samui/beach").text)
    assert f'data-still="/previews/{shas["Koh Samui/beach/IMG_2.jpg"]}/s256"' in beach


def test_unknown_folder(authed: TestClient, shas: dict[str, str]) -> None:
    response = authed.get("/browse?collection=photos-2019&path=nowhere")
    assert response.status_code == 404
    assert "There is no folder photos-2019/nowhere in the archive." in response.text


def test_pages(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "Pictures/many", "many", bucket=BUCKET)
        many_rows(cat)
        for number in range(250):
            add(cat, f"IMG_{number:04d}.jpg", collection="many")
    first = unescape(authed.get("/browse?collection=many").text)
    assert first.count('class="tile') == 200
    assert 'href="/browse?collection=many&path=&page=2">Next page' in first
    assert "Files 1 to 200 of 250" in first
    second = unescape(authed.get("/browse?collection=many&page=2").text)
    assert second.count('class="tile') == 50
    assert 'href="/browse?collection=many&path=&page=1">Previous page' in second
    assert "Next page" not in second


def test_pages_need_the_session(client: TestClient) -> None:
    for path in ("/browse", "/library", "/timeline"):
        assert client.get(path).status_code == 403


def test_pages_have_no_inline_script(authed: TestClient, shas: dict[str, str]) -> None:
    for path in ("/browse", f"/browse?collection={COLLECTION}", "/library?q=samui"):
        text = own(authed.get(path).text)
        assert re.findall(r"<script(?![^>]*\bsrc=)", text) == []
        assert "http://" not in text.replace("http://127.0.0.1", "")
        assert "https://" not in text.replace(f'href="{s3_folders.CONSOLE}/', "")  # only a link


def test_folder_without_a_picture_has_an_icon(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        add(cat, "letters/a.txt")
    text = authed.get("/browse").text
    art = re.search(r'<span class="folder-art">.*?</span>', text, re.S)
    assert art is not None and "<svg" in art[0]
    assert "<img" not in art[0] and 'class="sheet"' not in art[0]


def test_viewer_script_is_served(authed: TestClient) -> None:
    response = authed.get("/static/viewer.js")
    assert response.status_code == 200
    script = response.text
    assert script.startswith("// SPDX-License-Identifier: Apache-2.0")
    for word in ("showModal", "ArrowLeft", "ArrowRight", "dataset.action", "data.clip"):
        assert word in script
    assert "http" not in script


def test_home_links_to_browse(authed: TestClient) -> None:
    text = authed.get("/").text
    assert 'href="/browse"' in text
    assert 'href="/library"' in text


def test_unreadable_catalog_shows_fixed_words(
    authed: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    path = catalog.catalog_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a database" * 100)
    for url in ("/browse", "/browse?collection=x", "/library"):
        response = authed.get(url)
        assert response.status_code == 503, url
        assert "terminal window" in response.text
        assert str(path) not in unescape(response.text)
    assert str(path) in caplog.text


def test_live_photo_is_one_tile(authed: TestClient) -> None:
    from icedepot.core import media

    with catalog.open_catalog() as cat:
        still = add(cat, "day/IMG_9.HEIC", kind=media.PHOTO, variants=(media.GRID, media.P512))
        motion = add(
            cat,
            "day/IMG_9.MOV",
            kind=media.VIDEO,
            duration_s=2.8,
            variants=(media.GRID, media.POSTER, media.CLIP_5S),
        )
    text = unescape(authed.get(f"/browse?collection={COLLECTION}&path=day").text)
    assert f'data-motion="/previews/{motion}/clip480-5s"' in text
    assert f'data-still="/previews/{still}/p512"' in text
    assert '<span class="badge">Live</span>' in text
    assert f'data-still="/previews/{motion}/' not in text
    assert "IMG_9.MOV" not in text
    script = authed.get("/static/viewer.js").text
    assert "data.motion" in script


def samui(client: TestClient, view: str = "", path: str = "Koh+Samui") -> str:
    """The page of a folder, after choosing ``view`` in its switch."""
    address = f"/browse?collection={COLLECTION}&path={path}"
    if view:
        client.get(f"{address}&view={view}")
    return unescape(client.get(address).text)


def shown_display(text: str) -> str:
    """The display marked in the switch."""
    found = re.search(r'aria-current="true"><svg.*?</svg> (\w+)</a>', text)
    return found[1] if found else ""


def test_way_back(authed: TestClient, shas: dict[str, str]) -> None:
    beach = samui(authed, path="Koh+Samui/beach")
    back = re.search(r'id="page-back" href="([^"]*)">.*?</svg> ([^<]*)</a>', beach)
    assert back is not None
    assert back.groups() == (
        "/browse?collection=photos-2019&path=Koh+Samui",
        "Back to Koh Samui",
    )
    trail = re.search(r'<nav aria-label="Path">.*?</nav>', beach, re.S)
    assert trail is not None
    assert re.findall(r'<a href="([^"]*)"[^>]*>([^<]*)</a>', trail[0]) == [
        ("/browse", "Folders"),
        ("/browse?collection=photos-2019", "photos-2019"),
        ("/browse?collection=photos-2019&path=Koh+Samui", "Koh Samui"),
    ]
    assert '<span aria-current="page" title="beach">beach</span>' in trail[0]
    assert beach.count("<h1") == 1
    top = samui(authed, path="")
    assert "Back to Folders" in top


def test_first_page_and_errors_have_one_title(authed: TestClient, shas: dict[str, str]) -> None:
    for url in ("/browse", "/browse?collection=nothing"):
        text = authed.get(url).text
        assert text.count("<h1") == 1
        assert "<h1>Folders</h1>" in text
        assert 'class="page-head"' not in text


def test_display_is_kept(authed: TestClient, shas: dict[str, str]) -> None:
    text = authed.get("/browse").text
    assert shown_display(text) == "Thumbnails"
    assert 'class="folder-cards"' in text and 'class="tree"' not in text
    answer = authed.get(
        "/browse?collection=photos-2019&path=Koh+Samui&view=tree", follow_redirects=False
    )
    assert answer.status_code == 303
    assert answer.headers["location"] == "/browse?collection=photos-2019&path=Koh+Samui"
    cookie = answer.headers["set-cookie"]
    assert cookie.startswith("icedepot_folders=tree; ")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    text = authed.get("/browse").text
    assert 'class="tree"' in text and 'class="folder-cards"' not in text
    assert shown_display(text) == "Tree"
    authed.get("/browse?view=thumbnails")
    assert 'class="tree"' not in authed.get("/browse").text


@pytest.mark.parametrize("view", ["", "list", "tree; Path=/", "tree%0d%0aX-Evil: 1"])
def test_unknown_display_is_thumbnails(authed: TestClient, view: str) -> None:
    answer = authed.get(f"/browse?view={view}", follow_redirects=False)
    assert answer.headers["location"] == "/browse"
    assert answer.headers["set-cookie"].startswith("icedepot_folders=thumbnails; ")
    assert "x-evil" not in answer.headers
    authed.cookies.set("icedepot_folders", "nonsense")
    assert authed.get("/browse").status_code == 200


def test_switch_starts_at_the_first_page(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        many_rows(cat)
        for number in range(201):
            add(cat, f"IMG_{number:04d}.jpg", collection="many")
    text = unescape(authed.get("/browse?collection=many&page=2&added=3").text)
    assert 'href="/browse?collection=many&view=tree"' in text
    authed.get("/browse?view=tree")
    tree = unescape(authed.get("/browse?collection=many").text)
    assert tree.count('<label class="pick">') == 200
    assert 'href="/browse?collection=many&path=&page=2">Next page' in tree


def test_tree(authed: TestClient, shas: dict[str, str]) -> None:
    with catalog.open_catalog() as cat:
        add(cat, "x/y.jpg", collection="other")
        add(cat, "flat.jpg", collection="flat")
    text = samui(authed, "tree")
    tree = re.search(r'<nav class="tree".*?</nav>', text, re.S)
    assert tree is not None
    assert re.findall(r'<a href="([^"]*)"( aria-current="page")?>', tree[0]) == [
        ("/browse", ""),
        ("/browse?collection=flat", ""),
        ("/browse?collection=other", ""),
        ("/browse?collection=photos-2019", ""),
        ("/browse?collection=photos-2019&path=Koh+Samui", ' aria-current="page"'),
        ("/browse?collection=photos-2019&path=Koh+Samui%2Fbeach", ""),
    ]
    assert tree[0].count("<details open>") == 2
    assert tree[0].count("<details") == 3  # "flat" and "beach" have no arrow
    assert 'hx-get="/browse/tree?collection=other"' in tree[0]
    assert '<script src="/static/tree.js" defer></script>' in text


def test_a_name_with_a_backslash(authed: TestClient, shas: dict[str, str]) -> None:
    """Such a name exists on a Mac and on Linux."""
    with catalog.open_catalog() as cat:
        add(cat, "AC\\DC/live/a.jpg", collection="music")
    assert samui(authed, "tree")
    text = unescape(authed.get("/browse?collection=music&path=AC%5CDC").text)
    assert "<h1>AC\\DC</h1>" in text and "path=AC%5CDC%2Flive" in text


def columns(text: str) -> list[tuple[str, str, str]]:
    """The titles of the list: which order each shows, its link and its text."""
    head = re.search(r"<thead>.*?</thead>", text, re.S)
    assert head is not None
    return re.findall(
        r'<th scope="col" class="\w+"(?: aria-sort="(\w+)")?><a href="([^"]*)">(\w+)',
        unescape(head[0]),
    )


def test_columns_of_the_list(authed: TestClient, shas: dict[str, str]) -> None:
    text = samui(authed, "tree")
    place = "/browse?collection=photos-2019&path=Koh+Samui&sort="
    assert columns(text) == [
        ("ascending", f"{place}-name", "Name"),
        ("", f"{place}type", "Type"),
        ("", f"{place}-date", "Date"),
        ("", f"{place}-size", "Size"),
    ]
    assert text.count("<td></td>") == 1  # above the tick boxes
    top = authed.get("/browse").text
    assert [url for _, url, _ in columns(top)][1] == "/browse?sort=type"
    assert top.count("<td></td>") == 1  # above the tick boxes
    assert '<td class="date">Fri 5 Mar 2021</td>' in top  # of the newest file


def test_order_is_kept(authed: TestClient, shas: dict[str, str]) -> None:
    with catalog.open_catalog() as cat:
        add(cat, "big.txt", size=9000)
    top = f"/browse?collection={COLLECTION}"
    authed.get("/browse?view=tree")

    def listed(url: str = top) -> list[str]:
        rows = authed.get(url).text.split("<tbody>")[1].split("</tbody>")[0]
        return re.findall(r'class="name">([^<]*)<', rows)

    assert listed() == ["Koh Samui", "big.txt", "clip.mp4", "notes.txt"]
    answer = authed.get(f"{top}&page=3&sort=-size", follow_redirects=False)
    assert answer.status_code == 303
    cookie = answer.headers["set-cookie"]
    assert cookie.startswith("icedepot_sort=-size; ")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert listed() == ["Koh Samui", "big.txt", "clip.mp4", "notes.txt"]
    text = authed.get(top).text
    assert columns(text)[3][0] == "descending"
    assert columns(text)[3][1].endswith("&sort=size")
    authed.get(f"{top}&sort=size")
    assert listed() == ["Koh Samui", "notes.txt", "clip.mp4", "big.txt"]
    assert columns(authed.get("/browse").text)[3][0] == "ascending"
    authed.get("/browse?view=thumbnails")
    tiles = re.findall(r'<strong title="([^"]*)"', authed.get(top).text)
    assert tiles == ["big.txt", "clip.mp4", "notes.txt"]  # always by name


@pytest.mark.parametrize("sort", ["", "colour", "size; Path=/", "size%0d%0aX-Evil: 1"])
def test_unknown_order_is_by_name(authed: TestClient, shas: dict[str, str], sort: str) -> None:
    answer = authed.get(f"/browse?sort={sort}&view=tree", follow_redirects=False)
    assert answer.headers["location"] == "/browse"
    assert answer.headers.get_list("set-cookie")[1].startswith("icedepot_sort=name; ")
    assert "x-evil" not in answer.headers
    authed.cookies.set("icedepot_sort", "nonsense")
    assert columns(authed.get("/browse").text)[0][0] == "ascending"


def parts(text: str) -> dict[str, tuple[bool, str, str]]:
    """The parts of a folder's page: whether each is open, its title and its number."""
    found = re.findall(
        r'<details class="section" data-section="(\w+)"( open)?>\s*<summary>.*?'
        r'<h2>([^<]*)</h2> <span class="hint">([\d,]+)</span></summary>',
        text,
        re.S,
    )
    return {name: (bool(opened), title, number) for name, opened, title, number in found}


def test_titles_close_folders_and_files(authed: TestClient, shas: dict[str, str]) -> None:
    text = samui(authed)
    assert parts(text) == {"folders": (True, "Folders", "1"), "files": (True, "Files", "1")}
    assert '<script src="/static/sections.js" defer></script>' in text
    authed.cookies.set("icedepot_closed", "folders")
    both = parts(samui(authed))
    assert not both["folders"][0] and both["files"][0]
    # Where there is nothing else to see, a part is open.
    assert parts(authed.get("/browse").text) == {"folders": (True, "All folders", "1")}
    authed.cookies.set("icedepot_closed", "folders.files")
    assert parts(samui(authed, path="Koh Samui/beach")) == {"files": (True, "Files", "1")}
    assert not any(opened for opened, _, _ in parts(samui(authed)).values())


def test_tile_has_its_name_type_and_date(authed: TestClient, shas: dict[str, str]) -> None:
    text = samui(authed)
    assert '<strong title="IMG_1.jpg">IMG_1.jpg</strong>' in text
    assert '<span class="hint">Photo, Tue 2 Jul 2019</span>' in text


def test_branch_of_the_tree(authed: TestClient, shas: dict[str, str]) -> None:
    text = unescape(authed.get(f"/browse/tree?collection={COLLECTION}").text)
    assert "<html" not in text
    assert 'href="/browse?collection=photos-2019&path=Koh+Samui"' in text
    assert 'hx-get="/browse/tree?collection=photos-2019&path=Koh+Samui"' in text
    beach = unescape(authed.get(f"/browse/tree?collection={COLLECTION}&path=Koh+Samui").text)
    assert ">beach</span>" in beach and "<details" not in beach
    assert "<li>" not in authed.get("/browse/tree?collection=nothing").text


def test_list_of_a_folder(authed: TestClient, shas: dict[str, str]) -> None:
    text = samui(authed, "tree")
    rows = re.findall(r"<tr>.*?</tr>", text.split("<tbody>")[1], re.S)
    assert len(rows) == 2
    assert ">beach</strong>" in rows[0] and "1 file<" in rows[0] and "2.0 KB" in rows[0]
    assert '<td class="type">Folder</td>' in rows[0] and "Sat 20 Jul 2019" in rows[0]
    beach = shas["Koh Samui/beach/IMG_2.jpg"]
    assert f'<img src="/previews/{beach}/s256" alt=""' in rows[0]
    photo = shas["Koh Samui/IMG_1.jpg"]
    assert f'<img class="thumb" src="/previews/{photo}/s256" alt=""' in rows[1]
    assert f'data-still="/previews/{photo}/p1600"' in rows[1]
    assert 'data-name="IMG_1.jpg"' in rows[1]
    assert '<td class="type">Photo</td>' in rows[1]
    assert "Tue 2 Jul 2019" in rows[1] and "1.0 KB" in rows[1]
    assert 'form="restore-pick"' in rows[1]
    assert text.count('<dialog class="viewer') == 1
    assert text.count('id="restore-pick"') == 1
    assert 'class="tile' not in text
    top = samui(authed, "tree", path="")
    assert '<img class="thumb kind" src="/static/icons/text.svg"' in top


def test_live_photo_is_one_line(authed: TestClient) -> None:
    from icedepot.core import media

    with catalog.open_catalog() as cat:
        add(cat, "IMG_9.HEIC", kind=media.PHOTO, variants=(media.GRID,))
        motion = add(cat, "IMG_9.MOV", kind=media.VIDEO, duration_s=2.8, variants=(media.CLIP_5S,))
    text = samui(authed, "tree", path="")
    assert text.count('<label class="pick">') == 1
    assert '<span class="hint">Live</span>' in text
    assert f'data-motion="/previews/{motion}/clip480-5s"' in text


def test_names_are_text_in_the_tree(authed: TestClient) -> None:
    with catalog.open_catalog() as cat:
        add(cat, '<b>"x"</b> & y/<i>/a.jpg')
    authed.get("/browse?view=tree")
    text = authed.get(f"/browse?collection={COLLECTION}").text
    text += authed.get(f"/browse/tree?collection={COLLECTION}").text
    assert "<b>" not in text and "<i>" not in text
    assert "&lt;b&gt;" in text


def test_unreadable_catalog_in_the_tree(authed: TestClient) -> None:
    path = catalog.catalog_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a database" * 100)
    response = authed.get("/browse/tree?collection=x")
    assert response.status_code == 503
    assert "terminal window" in response.text and str(path) not in response.text


def test_tree_needs_the_session(client: TestClient) -> None:
    assert client.get("/browse/tree").status_code == 403


def test_ticked_in_the_tree_comes_back_to_it(authed: TestClient, shas: dict[str, str]) -> None:
    text = samui(authed, "tree")
    fields = dict(re.findall(r'<input type="hidden" name="([^"]*)" value="([^"]*)"', text))
    ticked = re.search(r'name="file" value="([^"]*)" form="restore-pick"', text)
    assert ticked is not None
    sent = {**fields, "file": ticked[1]}
    sent.pop("scope")
    answer = authed.post("/restore/add", data=sent)
    assert answer.status_code == 303
    after = authed.get(answer.headers["location"]).text
    assert "1 file added to the restore basket" in after
    assert 'class="tree"' in after and "<h1>Koh Samui</h1>" in after


def folder_boxes(text: str) -> list[tuple[str, str]]:
    """The folders that can be ticked, with the size the bar adds up."""
    found = re.findall(r'name="folder" value="([^"]*)" form="restore-pick" data-size="(\d+)"', text)
    return [(unescape(value), size) for value, size in found]


@pytest.mark.parametrize("display", ["thumbnails", "tree"])
def test_folders_can_be_ticked(authed: TestClient, shas: dict[str, str], display: str) -> None:
    with catalog.open_catalog() as cat:
        add(cat, '  <b>"odd" & co  /x.txt')
        cat.set_places(BUCKET, [], {}, None, None, (("Empty", ""),), ())
    authed.get(f"/browse?view={display}")
    top = authed.get("/browse").text
    assert [name for name, _ in folder_boxes(top)] == ["Empty", COLLECTION]
    assert top.count("data-selection") == 1 and 'formaction="/delete/files"' in top
    inside = authed.get(f"/browse?collection={COLLECTION}").text
    assert folder_boxes(inside) == [
        (f'{COLLECTION}/  <b>"odd" & co  ', "1000"),
        (f"{COLLECTION}/Koh Samui", "3000"),
    ]
    assert inside.count("data-selection") == 1 and 'name="file"' in inside
    empty = own(authed.get("/browse?collection=Empty").text)
    assert "data-selection" not in empty and "Open in S3" not in empty


def test_only_the_files_of_the_library_can_be_ticked(
    authed: TestClient, shas: dict[str, str]
) -> None:
    text = authed.get("/library").text
    assert text.count("data-selection") == 1 and not folder_boxes(text)


def test_a_folder_opens_in_s3(authed: TestClient) -> None:
    bucket = "icedepot-123456789012-eu-west-3"
    with catalog.open_catalog() as cat:
        cat.start_batch("b9", "Pictures/trips", "trips", bucket=bucket)
        for path in ("Koh Samui/a.jpg", "Koh Samui/b.jpg", "c.jpg"):
            add(cat, path, collection="trips", bucket=bucket)
        samui = "/browse?collection=trips&path=Koh Samui"
        address = f"{s3_folders.CONSOLE}/{bucket}?region=eu-west-3&prefix=data/trips/Koh%20Samui/"
        link = f'href="{address}" target="_blank" rel="noopener noreferrer">'
        text = unescape(authed.get(samui).text)
        assert text.count(link[:-1]) == 1 and "Open in S3" in text and 'class="in-s3"' not in text

        cat.set_places(bucket, [("data/trips/Koh Samui/a.jpg", "Family", "a.jpg")], {})
        left = own(unescape(authed.get(samui).text))
        assert "This S3 folder also holds files that IceDepot shows in other folders" in left
        assert "1 of its 2 files is shown here" in left and link + "data/trips/Koh Samui/" in left
        moved = own(unescape(authed.get("/browse?collection=Family").text))
        assert "In S3, these files are in another folder" in moved
        assert link + "data/trips/Koh Samui/" in moved

        cat.set_places(bucket, [("data/trips/c.jpg", "Family", "c.jpg")], {})
        for number in range(12):
            add(cat, "x.jpg", collection=f"from {number}", bucket=bucket)
            key = f"data/from {number}/x.jpg"
            cat.set_places(bucket, [(key, "Family", f"x{number}.jpg")], {})
        many = own(unescape(authed.get("/browse?collection=Family").text))
        assert "in more than one folder" in many and "and 3 more folders" in many
        assert many.count(s3_folders.CONSOLE) == 10
