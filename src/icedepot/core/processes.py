# SPDX-License-Identifier: Apache-2.0
"""How IceDepot starts other programs."""

from __future__ import annotations

import subprocess

# On Windows, a console program started by a program with no console (the background service
# runs under pythonw) opens a window of its own, unless this flag is given. 0 elsewhere.
NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)
