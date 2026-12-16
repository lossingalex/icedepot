# SPDX-License-Identifier: Apache-2.0
"""No telemetry, ever: nothing that could send traces or metrics is installed.

FastAPI depends on `opentelemetry-api`. On its own the API does nothing: it has no exporter and
sends nothing. This test fails if an OpenTelemetry SDK or exporter ever arrives as a dependency.
"""

from importlib.metadata import distributions


def test_no_telemetry_sdk_or_exporter_installed() -> None:
    names = {(dist.metadata["Name"] or "").lower() for dist in distributions()}
    found = sorted(
        name
        for name in names
        if name.startswith("opentelemetry-")
        and (name == "opentelemetry-sdk" or "exporter" in name or "distro" in name)
    )
    assert found == []
