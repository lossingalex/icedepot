# SPDX-License-Identifier: Apache-2.0
"""Settings for one run of the local web server."""

import secrets
from dataclasses import dataclass, field

LOOPBACK_HOST = "127.0.0.1"
TOKEN_COOKIE = "icedepot_token"  # noqa: S105 (a cookie name, not a secret)


def new_token() -> str:
    """A new random launch token (256 bits), made at each start."""
    return secrets.token_urlsafe(32)


@dataclass(frozen=True)
class ServerSettings:
    """What the server needs to know about this run: its port and its launch token."""

    port: int
    token: str = field(default_factory=new_token, repr=False)

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return frozenset({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset(f"http://{host}" for host in self.allowed_hosts)

    @property
    def launch_url(self) -> str:
        return f"http://{LOOPBACK_HOST}:{self.port}/?token={self.token}"
