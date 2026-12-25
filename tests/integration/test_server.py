# SPDX-License-Identifier: Apache-2.0
"""The real server over loopback: socket, launch token, cookie and redirect, end to end."""

import threading
import time

import httpx2 as httpx
import pytest

from icedepot.cli.main import bind_ipv6, bind_socket, make_server
from icedepot.web.settings import ServerSettings
from tests import fakes


@pytest.mark.slow
def test_launch_url_over_loopback() -> None:
    sock = bind_socket(0)
    settings = ServerSettings(port=sock.getsockname()[1])
    ipv6, _ = bind_ipv6(settings.port)
    server = make_server(settings, fakes.overview())
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock, *ipv6]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline, "server did not start"
            time.sleep(0.05)

        with httpx.Client(follow_redirects=True, timeout=5) as client:
            assert client.get(f"http://127.0.0.1:{settings.port}/").status_code == 403
            response = client.get(settings.launch_url)
            assert response.status_code == 200
            assert str(response.url) == f"http://127.0.0.1:{settings.port}/"
            assert "never deletes" in response.text
            assert client.get(f"http://127.0.0.1:{settings.port}/healthz").json()["status"] == "ok"
            # What a browser does with the friendly name: the same server, on ::1.
            for one in ipv6:
                address, port = one.getsockname()[:2]
                assert address == "::1"
                named = {"host": f"icedepot.localhost:{port}"}
                assert client.get(f"http://[::1]:{port}/", headers=named).status_code == 403
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        for one in (sock, *ipv6):
            one.close()
    assert not thread.is_alive()
