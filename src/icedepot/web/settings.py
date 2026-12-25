# SPDX-License-Identifier: Apache-2.0
"""Settings for one run of the local web server."""

import platform
import secrets
from dataclasses import dataclass, field

LOOPBACK_HOST = "127.0.0.1"
LOOPBACK_IPV6 = "::1"
FRIENDLY_HOST = "icedepot.localhost"
DEFAULT_PORT = 4233  # ICED on the keys of a phone
TOKEN_COOKIE = "icedepot_token"  # noqa: S105 (a cookie name, not a secret)


def new_token() -> str:
    """A new random launch token (256 bits), made at each start."""
    return secrets.token_urlsafe(32)


def every_browser_knows_the_name(mac_version: str | None = None) -> bool:
    """Whether every browser here finds ``icedepot.localhost`` by itself. Chrome, Edge and
    Firefox do everywhere; Safari asks macOS, which knows such names from macOS 26 on. The name
    itself is not looked up: that could ask a name server (safety rule 5)."""
    text = platform.mac_ver()[0] if mac_version is None else mac_version
    major = text.partition(".")[0]
    # An older Python is told 16 for macOS 26.
    return not major.isdigit() or int(major) >= 16


@dataclass(frozen=True)
class ServerSettings:
    """What the server needs to know about this run: its port, its launch token, and whether the
    link has the friendly name instead of 127.0.0.1."""

    port: int
    token: str = field(default_factory=new_token, repr=False)
    friendly: bool = False

    @property
    def allowed_hosts(self) -> frozenset[str]:
        names = (LOOPBACK_HOST, "localhost", FRIENDLY_HOST)
        return frozenset(f"{name}:{self.port}" for name in names)

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset(f"http://{host}" for host in self.allowed_hosts)

    @property
    def launch_url(self) -> str:
        return self._link(FRIENDLY_HOST if self.friendly else LOOPBACK_HOST)

    @property
    def friendly_url(self) -> str:
        return self._link(FRIENDLY_HOST)

    def _link(self, host: str) -> str:
        return f"http://{host}:{self.port}/?token={self.token}"
