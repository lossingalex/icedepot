# SPDX-License-Identifier: Apache-2.0
"""Sign in with the AWS CLI's own ``aws login``, started from the app, and out again with
``aws logout`` (specs/aws-sign-in).

``aws login`` opens AWS's page in the browser, waits for the answer on 127.0.0.1 and keeps the
sign-in in the AWS CLI's files. IceDepot only starts it, with a region from a fixed list, and
reads its messages to know how far it is. No password, code or key ever passes through here, and
the messages are never logged: only the exit code is.

The command never waits for an answer nobody can give. The region is passed to it, its input is
no terminal, so it leaves out what it only asks in one (checked in the source of AWS CLI
2.44.7), and its offer to set up AI coding tools is switched off as well. One question is left:
whether to replace the sign-in the AWS profile already has. It is passed on to the person. Any
other question gets no answer, which ends the command.
"""

from __future__ import annotations

import enum
import functools
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

import botocore.loaders
import botocore.session
from botocore.exceptions import BotoCoreError
from botocore.utils import generate_login_cache_key, get_login_token_cache_directory

from icedepot.core import auth, config
from icedepot.core.processes import NO_WINDOW

log = logging.getLogger(__name__)

MIN_VERSION = (2, 32, 0)
# From this version on, the AWS CLI notes the region of a sign-in, and it is renewed there.
NOTES_REGION = (2, 39, 0)
VERSION_SECONDS = 30.0  # the first start of a new AWS CLI can be slow
# The AWS CLI itself waits 10 minutes for the browser, then ends with an error like any other.
CLI_WAITS_SECONDS = 10 * 60.0
LIMIT_SECONDS = 11 * 60.0
# A line without its end, unchanged for this long, is a question.
QUESTION_SECONDS = 1.0
END_SECONDS = 5.0
KEPT_OUTPUT = 20_000  # characters
LOGOUT_SECONDS = 30.0
LOGOUT_TRIES = 2

WINDOWS = "win32"
# Where AWS's installers and Homebrew put the command: a server started by the system in the
# background has a shorter PATH than a terminal.
_USUAL_PLACES = {
    "darwin": ("/usr/local/bin/aws", "/opt/homebrew/bin/aws", "~/.local/bin/aws"),
    "linux": ("/usr/local/bin/aws", "~/.local/bin/aws", "/snap/bin/aws"),
    WINDOWS: (r"C:\Program Files\Amazon\AWSCLIV2\aws.exe",),
}
_VERSION = re.compile(r"^aws-cli/(\d+)\.(\d+)\.(\d+)")
_PAGE = re.compile(
    r"https://(?:(?:[a-z0-9-]+\.)?signin\.(?:[a-z]{2,3}(?:-[a-z]+)+-\d+\.)?(?:amazonaws|aws\.amazon)\.com"
    r"|[a-z0-9-]+\.oauth\.signin\.aws)/[^\s\"'<>]+"
)
_REPLACE = re.compile(
    r"already configured to use session (?P<old>arn:\S+?)\.\s+Do you want to overwrite it to use "
    r"(?P<new>arn:\S+) instead\?"
)
# What a profile holds when it signs in another way, in the order the AWS CLI looks. Such a
# profile would not use the new sign-in, and old AWS CLIs do not say so.
_OTHER_KINDS = (
    ("web_identity_token_file", "Web Identity"),
    ("sso_role_name", "IAM Identity Center"),
    ("sso_account_id", "IAM Identity Center"),
    ("aws_access_key_id", "access key"),
    ("role_arn", "assumed role"),
    ("credential_process", "credential process"),
)


class Problem(enum.Enum):
    """Why nobody is signed in."""

    NO_CLI = "no-cli"
    OLD_CLI = "old-cli"
    SILENT_CLI = "silent-cli"  # there is one, but it does not say its version
    OTHER_KIND = "other-kind"  # the profile signs in another way
    KEPT = "kept"  # the person kept the sign-in the profile has
    CANCELLED = "cancelled"
    TIMED_OUT = "timed-out"
    FAILED = "failed"


@dataclass(frozen=True)
class Cli:
    """The AWS CLI of this computer. ``command`` starts it."""

    command: tuple[str, ...]
    version: tuple[int, int, int]

    @property
    def text(self) -> str:
        return ".".join(str(part) for part in self.version)

    @property
    def new_enough(self) -> bool:
        return self.version >= MIN_VERSION


def places(system: str = sys.platform) -> list[str]:
    """The full path of every ``aws`` command found, the one a terminal would start first.

    On Windows only ``aws.exe`` counts: a ``.cmd`` would be run by a shell. A path that is not
    full is refused, because Windows also looks in the current folder.
    """
    name = "aws.exe" if system == WINDOWS else "aws"
    usual = [os.path.expanduser(place) for place in _USUAL_PLACES.get(system, ())]
    found: list[str] = []
    for place in (shutil.which(name), *usual):
        if place is None or not os.path.isabs(place) or not os.path.isfile(place):
            continue
        if _in_current_folder(place) or not os.access(place, os.X_OK):
            continue
        if place not in found:
            found.append(place)
    return found


def _in_current_folder(place: str) -> bool:
    try:
        return Path(place).parent == Path.cwd()
    except OSError:  # the current folder is gone
        return False


def read_version(command: tuple[str, ...]) -> Cli | None:
    """Ask the AWS CLI for its version. None when it does not answer like one."""
    try:
        done = subprocess.run(  # noqa: S603 - a full path and a fixed argument, no shell
            [*command, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=VERSION_SECONDS,
            stdin=subprocess.DEVNULL,
            env=environment(),
            creationflags=NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.warning("The AWS CLI could not be asked for its version: %s", type(error).__name__)
        return None
    # Version 1 wrote it to stderr with old Pythons.
    found = _VERSION.match(done.stdout.strip() or done.stderr.strip())
    if found is None:
        return None
    major, minor, patch = (int(part) for part in found.groups())
    return Cli(command, (major, minor, patch))


def problem_of(cli: Cli | None) -> Problem | None:
    """Why this AWS CLI cannot sign in or out, or None when it can."""
    if cli is None:
        return Problem.SILENT_CLI if places() else Problem.NO_CLI
    return None if cli.new_enough else Problem.OLD_CLI


def installed() -> Cli | None:
    """The first AWS CLI that can sign in, or else the first one that says its version: an old
    one from another installer may come before the new one."""
    first: Cli | None = None
    for place in places():
        cli = read_version((place,))
        if cli is not None and cli.new_enough:
            return cli
        first = first or cli
    return first


def environment(given: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of the AWS CLI: this one, without anything that asks or pages."""
    return {
        **(os.environ if given is None else given),
        "AWS_CLI_AUTO_PROMPT": "off",
        "AWS_CLI_AGENT_TOOLKIT_HINT_DISABLED": "true",
        "AWS_PAGER": "",
    }


# Regions.


@functools.cache
def regions() -> dict[str, str]:
    """Every region of AWS (without those of China and governments) that this IceDepot knows, by
    code, with its name. It comes with IceDepot: nothing is asked of AWS."""
    data = botocore.loaders.Loader().load_data("endpoints")  # a session would need the profile
    [found] = [part["regions"] for part in data["partitions"] if part["partition"] == "aws"]
    names = {str(code): str(region["description"]) for code, region in found.items()}
    return dict(sorted(names.items(), key=lambda item: item[1]))


@dataclass(frozen=True)
class Profile:
    """What the AWS profile of this computer says, without any secret. ``session`` is who
    ``aws login`` signed in last (an ARN). ``other_kind`` names the other way to sign in that
    the profile is set up for, "" for none. ``shared_with`` are the other profiles signed in as
    the same user: the AWS CLI keeps one sign-in for all of them."""

    name: str = "default"
    region: str | None = None
    session: str | None = None
    other_kind: str = ""
    shared_with: tuple[str, ...] = ()


def read_profile() -> Profile:
    """The profile ``aws login`` would use: the one of AWS_PROFILE, or ``default``."""
    session = botocore.session.get_session()
    name = str(session.profile or "default")
    try:
        profiles = session.full_config.get("profiles", {})
    except BotoCoreError:  # the AWS settings cannot be read: the AWS CLI will say so
        return Profile(name)
    values = profiles.get(name, {})
    region, signed_in = values.get("region"), values.get("login_session")
    if not isinstance(signed_in, str):
        signed_in = None
    same = [
        other
        for other, its in profiles.items()
        if signed_in and other != name and its.get("login_session") == signed_in
    ]
    return Profile(
        name,
        region if isinstance(region, str) else None,
        signed_in,
        _other_kind(values),
        tuple(sorted(same)),
    )


def _other_kind(values: Mapping[str, object]) -> str:
    if os.environ.get("AWS_ACCESS_KEY_ID"):  # goes before every profile
        return "access key"
    return next((kind for key, kind in _OTHER_KINDS if key in values), "")


def person(arn: str) -> str:
    """A sign-in in words: the user's name and the account."""
    identity = auth.Identity(arn.split(":")[4] if arn.count(":") >= 5 else "", arn)
    return f"{identity.name} (AWS account {identity.account_id})"


def known_region(profile: Profile) -> str | None:
    """The region of the archive as this computer knows it, when it is in the list."""
    try:
        saved = config.load().region
    except config.ConfigError:
        saved = None
    found = saved or _aws_region(profile)
    return found if found in regions() else None


def _aws_region(profile: Profile) -> str | None:
    """The region of the AWS settings, as boto3 reads them."""
    return os.environ.get("AWS_DEFAULT_REGION") or profile.region


def sign_in_region(cli: Cli, profile: Profile, chosen: str) -> str:
    """The region to sign in through. A sign-in counts for every region, but it is renewed only
    where it was made. With an AWS CLI that does not note that region, boto3 renews it in the
    region of the AWS settings, so it has to be made there."""
    settings = _aws_region(profile)
    if cli.version < NOTES_REGION and settings in regions():
        return settings
    return chosen


def keep_region(region: str) -> None:
    """Save the region in IceDepot's settings, unless they or the AWS settings name it already.
    Raises config.ConfigError or OSError."""
    if region not in regions():
        raise config.ConfigError(f"{region!r} is not a region IceDepot knows.")
    saved = config.load()
    in_use = saved.region or _aws_region(read_profile())
    if in_use != region:
        config.save(replace(saved, region=region))


# The run.


@dataclass(frozen=True)
class Question:
    """The profile belongs to ``old``; the browser signed in ``new``."""

    old: str
    new: str


@dataclass(frozen=True)
class View:
    """A moment of a run. ``page`` is AWS's sign-in page, for a browser that did not open.
    ``answered``: the person answered the question, and the command saves."""

    running: bool = True
    page: str = ""
    question: Question | None = None
    answered: bool = False
    problem: Problem | None = None

    @property
    def signed_in(self) -> bool:
        return not self.running and self.problem is None


class LoginRun:
    """One ``aws login``. ``run`` blocks until it ends; the other methods are for other
    threads."""

    def __init__(
        self,
        cli: Cli,
        region: str,
        *,
        clock: Callable[[], float] = time.monotonic,
        limit: float = LIMIT_SECONDS,
    ) -> None:
        if region not in regions():
            raise ValueError("not a region of the list")
        self._cli = cli
        self._region = region
        self._clock = clock
        self._limit = limit
        self._guard = threading.Lock()
        self._view = View()
        self._cancelled = threading.Event()
        self._answer: bool | None = None

    def view(self) -> View:
        with self._guard:
            return self._view

    def _set(self, **values: object) -> None:
        with self._guard:
            self._view = replace(self._view, **values)  # type: ignore[arg-type]

    def cancel(self) -> None:
        self._cancelled.set()

    def answer(self, question: Question, replace_it: bool) -> bool:
        """Answer the question that was shown. False when it is not asked (any more)."""
        with self._guard:
            if self._view.question != question or self._answer is not None:
                return False
            self._answer = replace_it
            self._view = replace(self._view, question=None, answered=True)
            return True

    def arguments(self) -> list[str]:
        return [*self._cli.command, "login", "--region", self._region, "--color", "off"]

    def run(self) -> View:
        try:
            process = subprocess.Popen(  # noqa: S603 - fixed arguments, no shell
                self.arguments(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=environment(),
                creationflags=NO_WINDOW,
            )
        except OSError as error:
            log.warning("aws login could not be started: %s", type(error).__name__)
            self._set(running=False, problem=Problem.FAILED)
            return self.view()
        try:
            problem = self._follow(process)
        finally:
            _end(process)
        if problem is Problem.FAILED:
            log.warning("aws login ended with exit code %s", process.returncode)
        self._set(running=False, question=None, problem=problem)
        return self.view()

    def _follow(self, process: subprocess.Popen[bytes]) -> Problem | None:
        """Read what the command says until it ends. Why it did not sign in, or None."""
        said: queue.Queue[bytes | None] = queue.Queue()
        threading.Thread(target=_read, args=(process, said), daemon=True).start()
        started = self._clock()
        until = started + self._limit
        text = ""
        answered = False
        quiet_since = self._clock()
        saving_until = quiet_since
        while True:
            # What already ended counts as it ended. After an answer the command writes the AWS
            # settings: it is not stopped in the middle of that.
            if process.poll() is None and self._clock() >= saving_until:
                if self._cancelled.is_set():
                    return Problem.CANCELLED
                if self._clock() >= until:
                    return Problem.TIMED_OUT
            with self._guard:
                answer, waiting = self._answer, self._view.question is not None
            if answer is not None and not answered:
                _write(process, b"y\n" if answer else b"n\n")
                answered = True
                text = ""  # the same line is no new question
                saving_until = self._clock() + END_SECONDS
            try:
                piece = said.get(timeout=0.2)
            except queue.Empty:
                if process.poll() is not None:
                    # It has ended. The browser it opened may still hold its output open.
                    break
                piece = b""
            if piece is None:
                break
            if piece:
                text = (text + piece.decode("utf-8", "replace"))[-KEPT_OUTPUT:]
                quiet_since = self._clock()
                self._learn(text)
                continue
            quiet = self._clock() - quiet_since >= QUESTION_SECONDS
            if quiet and not waiting and _open_question(text):
                log.warning("aws login asked something IceDepot does not know: no answer")
                _close(process)
                text = ""
        return self._outcome(process, self._clock() - started)

    def _learn(self, text: str) -> None:
        found = _PAGE.search(text)
        if found is not None and text[found.end() : found.end() + 1]:  # the whole address
            self._set(page=found.group())
        # The one known question, wherever it is: a browser may write to the same output.
        known = _REPLACE.search(text)
        if known is not None:
            with self._guard:
                if self._answer is None:
                    question = Question(known["old"], known["new"])
                    self._view = replace(self._view, question=question)

    def _outcome(self, process: subprocess.Popen[bytes], seconds: float) -> Problem | None:
        try:
            code = process.wait(END_SECONDS)
        except subprocess.TimeoutExpired:
            return Problem.FAILED
        if self._answer is False:
            return Problem.KEPT
        if code == 0:
            return None
        return Problem.TIMED_OUT if seconds >= CLI_WAITS_SECONDS else Problem.FAILED


def _open_question(text: str) -> bool:
    """Whether the last line is unfinished and ends like a question."""
    return text.rsplit("\n", 1)[-1].rstrip().endswith((":", "?", "]", ")", ">"))


def _read(process: subprocess.Popen[bytes], said: queue.Queue[bytes | None]) -> None:
    if process.stdout is not None:
        with process.stdout:
            while piece := os.read(process.stdout.fileno(), 4096):
                said.put_nowait(piece)
    said.put_nowait(None)


def _write(process: subprocess.Popen[bytes], line: bytes) -> None:
    try:
        if process.stdin is not None:
            process.stdin.write(line)
            process.stdin.flush()
    except (OSError, ValueError):  # it ended meanwhile, or its input is closed
        pass


def _close(process: subprocess.Popen[bytes]) -> None:
    try:
        if process.stdin is not None:
            process.stdin.close()
    except OSError:
        pass


def _end(process: subprocess.Popen[bytes]) -> None:
    """Make sure the command is gone."""
    _close(process)
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(END_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


# Signing out.


def signed_in_here(profile: Profile) -> bool:
    """Whether the AWS CLI keeps a sign-in of this profile on this computer. Only looks whether
    the file is there: what is in it is never read here."""
    if not profile.session:
        return False
    name = f"{generate_login_cache_key(profile.session)}.json"
    return os.path.lexists(os.path.join(get_login_token_cache_directory(), name))


def sign_out(cli: Cli, profile: Profile) -> bool:
    """Run ``aws logout`` for this profile only. Whether its sign-in is gone from this computer.

    It is AWS's command that removes the file. AWS itself is not told: the session goes on there
    until its end, for whoever has a copy of the file. ``auth.let_go`` is for the caller.
    """
    for _ in range(LOGOUT_TRIES):  # a program that renews the sign-in just now writes it again
        try:
            done = subprocess.run(  # noqa: S603 - a full path and no shell
                [*cli.command, "logout", f"--profile={profile.name}", "--color", "off"],
                capture_output=True,
                timeout=LOGOUT_SECONDS,
                stdin=subprocess.DEVNULL,
                env=environment(),
                creationflags=NO_WINDOW,
                check=False,
            )
            if done.returncode != 0:
                log.warning("aws logout ended with exit code %s", done.returncode)
        except (OSError, subprocess.SubprocessError) as error:
            log.warning("aws logout could not be run: %s", type(error).__name__)
        if not signed_in_here(profile):
            return True
    return False
