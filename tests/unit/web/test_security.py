# SPDX-License-Identifier: Apache-2.0
"""The local server's hardening: every scenario of specs/local-web-server."""

import base64
import hashlib
import re

import pytest
from fastapi.testclient import TestClient

from icedepot.web.settings import TOKEN_COOKIE, ServerSettings, new_token

from .conftest import PORT


def assert_security_headers(response, *, static: bool = False) -> None:
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
    assert response.headers["cache-control"] == ("no-cache" if static else "no-store")
    assert not any(name.lower().startswith("access-control-") for name in response.headers)


def test_token_is_random_and_long_enough() -> None:
    tokens = {new_token() for _ in range(20)}
    assert len(tokens) == 20
    assert all(len(token) >= 43 for token in tokens)  # 32 bytes, base64: 256 bits


def test_settings_repr_hides_the_token(settings: ServerSettings) -> None:
    assert settings.token not in repr(settings)


def test_launch_url_sets_cookie_and_redirects_without_token(
    client: TestClient, settings: ServerSettings
) -> None:
    response = client.get(f"/?token={settings.token}")
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{TOKEN_COOKIE}={settings.token};")
    assert "HttpOnly" in cookie
    assert "SameSite=Strict" in cookie
    assert "Path=/" in cookie
    assert_security_headers(response)


def test_after_launch_the_home_page_loads(client: TestClient, settings: ServerSettings) -> None:
    client.get(f"/?token={settings.token}")
    response = client.get("/")
    assert response.status_code == 200
    assert "IceDepot" in response.text


@pytest.mark.parametrize("path", ["/", "/healthz", "/static/icedepot.css", "/nope"])
def test_no_cookie_is_refused(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 403
    assert "IceDepot session is not open" in response.text
    assert "never deletes" not in response.text
    assert_security_headers(response)


def test_wrong_token_in_url_is_refused(client: TestClient) -> None:
    response = client.get("/?token=wrong")
    assert response.status_code == 403
    assert "set-cookie" not in response.headers


def test_wrong_cookie_is_refused(client: TestClient) -> None:
    client.cookies.set(TOKEN_COOKIE, "wrong")
    assert client.get("/").status_code == 403


def test_cookie_from_an_earlier_run_is_refused(client: TestClient) -> None:
    earlier = ServerSettings(port=PORT)
    client.cookies.set(TOKEN_COOKIE, earlier.token)
    assert client.get("/").status_code == 403


def test_garbled_cookie_header_is_refused(client: TestClient) -> None:
    response = client.get("/", headers={"cookie": 'a="\\'})
    assert response.status_code == 403


@pytest.mark.parametrize(
    "host",
    [
        f"evil.example:{PORT}",
        "127.0.0.1:1",
        "localhost",
        "127.0.0.1",
        f"other.localhost:{PORT}",
        "icedepot.localhost",
    ],
)
def test_bad_host_is_refused(authed: TestClient, host: str) -> None:
    response = authed.get("/", headers={"host": host})
    assert response.status_code == 400
    assert_security_headers(response)


@pytest.mark.parametrize(
    "host", [f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"icedepot.localhost:{PORT}"]
)
def test_good_hosts_are_accepted(authed: TestClient, host: str) -> None:
    assert authed.get("/healthz", headers={"host": host}).status_code == 200


@pytest.mark.parametrize("origin", ["https://evil.example", "null", f"http://127.0.0.1:{PORT + 1}"])
def test_cross_site_post_is_refused(authed: TestClient, origin: str) -> None:
    response = authed.post("/healthz", headers={"origin": origin})
    assert response.status_code == 403
    assert_security_headers(response)


@pytest.mark.parametrize(
    "origin",
    [f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}", f"http://icedepot.localhost:{PORT}"],
)
def test_same_origin_post_passes_the_origin_check(authed: TestClient, origin: str) -> None:
    # No POST routes exist yet: getting past the middleware means a 405 from the router.
    assert authed.post("/healthz", headers={"origin": origin}).status_code == 405


def test_post_without_cookie_is_refused(client: TestClient) -> None:
    assert client.post("/healthz").status_code == 403


@pytest.mark.parametrize("origin", ["https://evil.example", f"http://127.0.0.1:{PORT}"])
def test_no_cors_headers(authed: TestClient, origin: str) -> None:
    for response in (
        authed.get("/", headers={"origin": origin}),
        authed.options("/", headers={"origin": origin, "access-control-request-method": "POST"}),
    ):
        assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("path", ["/", "/healthz", "/static/icedepot.css"])
def test_security_headers_on_success(authed: TestClient, path: str) -> None:
    response = authed.get(path)
    assert response.status_code == 200
    assert_security_headers(response, static=path.startswith("/static/"))


def test_security_headers_on_not_found(authed: TestClient) -> None:
    response = authed.get("/nope")
    assert response.status_code == 404
    assert_security_headers(response)


def test_a_missing_static_file_is_not_kept_by_the_browser(authed: TestClient) -> None:
    """Its page has the frame of every page, with the account signed in to."""
    response = authed.get("/static/nothing-here")
    assert response.status_code == 404
    assert_security_headers(response)


def test_no_api_docs_are_served(authed: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert authed.get(path).status_code == 404


@pytest.mark.parametrize("token", ["%C3%A9t%C3%A9", "caf%C3%A9"])
def test_token_with_other_characters_is_refused(client: TestClient, token: str) -> None:
    response = client.get(f"/?token={token}")
    assert response.status_code == 403
    assert_security_headers(response)


def test_cookie_with_other_characters_is_refused(client: TestClient) -> None:
    response = client.get("/", headers={"cookie": f"{TOKEN_COOKIE}=été".encode()})
    assert response.status_code == 403
    assert "IceDepot session is not open" in response.text


def test_vendored_files_are_checked_at_each_use(authed: TestClient) -> None:
    first = authed.get("/static/icedepot.css")
    again = authed.get("/static/icedepot.css", headers={"if-none-match": first.headers["etag"]})
    assert again.status_code == 304
    assert_security_headers(again, static=True)


BROWSER = {"accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


def test_a_browser_without_the_session_gets_a_page(client: TestClient) -> None:
    for path in ("/", "/?token=wrong", "/gallery", "/nope"):
        response = client.get(path, headers=BROWSER)
        assert response.status_code == 403
        assert response.headers["content-type"] == "text/html; charset=utf-8"
        assert "This IceDepot session is not open in this browser tab" in response.text
        assert "icedepot service open" in response.text
        assert "/static/" not in response.text and "<script" not in response.text
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-frame-options"] == "DENY"
        policy = response.headers["content-security-policy"]
        style = re.search(r"<style>(.*)</style>", response.text, re.DOTALL)
        assert style is not None
        digest = base64.b64encode(hashlib.sha256(style[1].encode()).digest()).decode()
        assert policy == (
            f"default-src 'none'; style-src 'sha256-{digest}'; frame-ancestors 'none'"
        )


def test_unknown_address_in_a_browser(authed: TestClient) -> None:
    response = authed.get("/nope", headers=BROWSER)
    assert response.status_code == 404
    assert "<h1>Page not found</h1>" in response.text
    assert_security_headers(response)
    assert authed.get("/nope").json() == {"detail": "Not Found"}
