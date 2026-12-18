# SPDX-License-Identifier: Apache-2.0
"""`python -m icedepot` runs the command line, as the background service does."""

from icedepot.cli import app

if __name__ == "__main__":
    app(prog_name="icedepot")
