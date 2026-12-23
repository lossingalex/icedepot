# SPDX-License-Identifier: Apache-2.0
"""A stand-in for the AWS CLI. It talks like ``aws login`` and ``aws logout`` of AWS CLI 2.32 to
2.44 (texts taken from its source), opens nothing and asks nobody. Run with ``-I``: it needs only
Python. For ``logout`` it removes the file named by ``ICEDEPOT_TEST_TOKEN``.

The first argument says how it behaves; the rest is what IceDepot passes. It writes the
arguments, and what it read as an answer, to the file named by ``ICEDEPOT_TEST_CLI_LOG``.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from icedepot.core.aws_login import Cli

OLD = "arn:aws:iam::123456789012:user/someone"
NEW = "arn:aws:iam::123456789012:user/icedepot"
PAGE = "https://eu-west-3.signin.aws.amazon.com/v1/authorize?response_type=code&state=1234"

SCRIPT = r'''
import configparser, hashlib, json, os, subprocess, sys, time
mode, *given = sys.argv[1:]
log = os.environ.get("ICEDEPOT_TEST_CLI_LOG")

def note(**what):
    if log:
        with open(log, "a", encoding="utf-8") as out:
            out.write(json.dumps(what) + "\n")

def say(text):
    sys.stdout.write(text)
    sys.stdout.flush()

def ask(text):
    say(text)
    answer = sys.stdin.readline()
    note(answer=answer)
    if not answer:
        sys.exit(255)
    return answer.strip()

def keep_sign_in():
    """As ``aws login``: name the user in the profile, and save the sign-in's file."""
    profile = os.environ.get("AWS_PROFILE", "default")
    section = "default" if profile == "default" else "profile " + profile
    place = os.environ["AWS_CONFIG_FILE"]
    settings = configparser.RawConfigParser(default_section="none")
    settings.read(place, encoding="utf-8")
    if not settings.has_section(section):
        settings.add_section(section)
    settings.set(section, "login_session", NEW)
    with open(place, "w", encoding="utf-8") as out:
        settings.write(out)
    folder = os.environ["AWS_LOGIN_CACHE_DIRECTORY"]
    os.makedirs(folder, exist_ok=True)
    name = hashlib.sha256(NEW.encode()).hexdigest() + ".json"
    open(os.path.join(folder, name), "w").close()

typed = sys.stdin.read() if given[0] == "logout" else None  # "" at once: nobody to ask
note(arguments=given, prompt=os.environ.get("AWS_CLI_AUTO_PROMPT"), pid=os.getpid(),
     tty=sys.stdin.isatty(), typed=typed)
if given == ["--version"]:
    say(mode + "\n")
    sys.exit(0)
if given[0] == "logout":
    token = os.environ["ICEDEPOT_TEST_TOKEN"]
    if mode == "logout fails":
        sys.exit(255)
    if mode == "logout slowly":
        time.sleep(1.5)
    os.remove(token)
    if mode == "logout and renewed" and not os.path.exists(log + ".once"):
        for name in (token, log + ".once"):  # another program saves it again
            open(name, "w").close()
    say("Removed cached login credentials for profile 'default'.\n")
    sys.exit(0)
say("Attempting to open your default browser.\nIf the browser does not open, open the "
    "following URL:\n\n" + PAGE + "\n")
if mode == "waits":
    time.sleep(60)
if mode == "gives up":  # once the test lets it
    while not os.path.exists(log + ".end"):
        time.sleep(0.02)
    sys.exit(255)
if mode == "fails":
    say("\naws: [ERROR]: An error occurred (AccessDenied)\n")
    sys.exit(254)
if mode in ("replaces", "replaces slowly", "replaces noisily"):
    say("\nProfile default is already configured to use session " + OLD)
    end = "[42:42:1222] ERROR: a line of the browser\n" if mode == "replaces noisily" else ""
    if ask(". Do you want to overwrite it to use " + NEW + " instead? (y/n): " + end) != "y":
        time.sleep(1.5 * (mode == "replaces slowly"))
        sys.exit(0)
    time.sleep(1.5 * (mode == "replaces slowly"))  # a busy computer
    note(saved=True)
if mode == "unknown":
    ask("\nWhat is your favourite colour? [blue]: ")
if mode == "unknown arrow":
    ask("\nYour choice >")
if mode == "browser":  # the browser lives on with the command's output still open
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
keep_sign_in()
say("\nUpdated profile default to use " + NEW + " credentials.\n")
'''


def stand_in(folder: Path, mode: str, version: tuple[int, int, int] = (2, 44, 7)) -> Cli:
    script = folder / "aws_stand_in.py"
    names = f"PAGE, OLD, NEW = {PAGE!r}, {OLD!r}, {NEW!r}\n"
    script.write_text(names + SCRIPT, encoding="utf-8")
    return Cli((sys.executable, "-I", str(script), mode), version)


def signed_in(monkeypatch: pytest.MonkeyPatch, *more: str, profile: str = "default") -> Path:
    """Sign ``profile`` in as NEW, as ``aws login`` leaves it. ``more`` are other lines of the AWS
    settings. The sign-in's file, which is empty: IceDepot never reads it itself."""
    config = Path(os.environ["AWS_CONFIG_FILE"])
    config.parent.mkdir(parents=True, exist_ok=True)
    section = "default" if profile == "default" else f"profile {profile}"
    lines = [f"[{section}]", f"login_session = {NEW}", *more]
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    token = token_file(NEW)
    token.parent.mkdir(parents=True, exist_ok=True)
    token.touch()
    monkeypatch.setenv("ICEDEPOT_TEST_TOKEN", str(token))
    return token


def token_file(arn: str) -> Path:
    """Where the AWS CLI keeps the sign-in of ``arn``."""
    name = hashlib.sha256(arn.encode()).hexdigest() + ".json"
    return Path(os.environ["AWS_LOGIN_CACHE_DIRECTORY"]) / name


def said(log: Path) -> list[dict[str, object]]:
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def wait_for(ready: object, seconds: float = 15.0) -> None:
    """Wait until ``ready()`` is true."""
    until = time.monotonic() + seconds
    while not ready():  # type: ignore[operator]
        assert time.monotonic() < until, "it never happened"
        time.sleep(0.02)


def alive(pid: int) -> bool:
    if sys.platform == "win32":
        found = subprocess.run(  # noqa: S603
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        )
        return str(pid) in found.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True
