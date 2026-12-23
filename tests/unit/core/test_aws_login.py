# SPDX-License-Identifier: Apache-2.0
"""``aws login`` run by the app (specs/aws-sign-in), with a stand-in for the AWS CLI."""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest

from icedepot.core import auth, aws_login, config
from icedepot.core.aws_login import LoginRun, Problem, Question, View
from tests.aws_cli import (
    NEW,
    OLD,
    PAGE,
    alive,
    said,
    signed_in,
    stand_in,
    token_file,
    wait_for,
)

ASKED = Question(OLD, NEW)


@pytest.fixture(autouse=True)
def aws_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """AWS settings of this test only, and no AWS variable of the computer."""
    for name in [name for name in os.environ if name.startswith("AWS_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "aws-config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "aws-credentials"))
    monkeypatch.setenv("AWS_LOGIN_CACHE_DIRECTORY", str(tmp_path / "aws-login"))
    return tmp_path


@pytest.fixture
def log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "cli.log"
    monkeypatch.setenv("ICEDEPOT_TEST_CLI_LOG", str(path))
    return path


class Running:
    def __init__(self, run: LoginRun) -> None:
        self.run = run
        self._thread = threading.Thread(target=run.run, daemon=True)
        self._thread.start()

    def end(self) -> View:
        self._thread.join(15)
        assert not self._thread.is_alive()
        return self.run.view()


@pytest.fixture
def running(tmp_path: Path) -> Iterator[Any]:
    started: list[Running] = []

    def start(mode: str, **options: Any) -> Running:
        started.append(Running(LoginRun(stand_in(tmp_path, mode), "eu-west-3", **options)))
        return started[-1]

    yield start
    for one in started:
        one.run.cancel()
        one.end()


def test_signs_in(running: Any, log: Path) -> None:
    found = running("works").end()
    assert found.signed_in and found.page == PAGE
    [start] = said(log)
    assert start["arguments"] == ["login", "--region", "eu-west-3", "--color", "off"]
    assert start["prompt"] == "off" and start["tty"] is False


def test_the_browser_may_keep_the_output_open(running: Any) -> None:
    assert running("browser").end().signed_in  # long before the 20 seconds it stays open


@pytest.mark.parametrize(("replace_it", "typed"), [(True, "y\n"), (False, "n\n")])
def test_the_person_answers_the_known_question(
    running: Any, log: Path, replace_it: bool, typed: str
) -> None:
    login = running("replaces")
    wait_for(lambda: login.run.view().question)
    assert login.run.view().question == ASKED
    assert login.run.view().running
    # An answer to something else than what is asked is no answer.
    assert not login.run.answer(Question(OLD, OLD), True)
    assert login.run.answer(ASKED, replace_it)
    assert not login.run.answer(ASKED, not replace_it)  # the first answer counts
    found = login.end()
    assert found.problem is (None if replace_it else Problem.KEPT)
    assert found.question is None
    assert said(log)[1] == {"answer": typed}


@pytest.mark.parametrize("replace_it", [True, False])
def test_a_slow_command_is_not_asked_twice(
    running: Any, log: Path, caplog: pytest.LogCaptureFixture, replace_it: bool
) -> None:
    login = running("replaces slowly")
    wait_for(lambda: login.run.view().question)
    assert login.run.answer(ASKED, replace_it)
    found = login.end()
    assert found.problem is (None if replace_it else Problem.KEPT)
    assert ({"saved": True} in said(log)) is replace_it
    assert "does not know" not in caplog.text


def test_cancel_does_not_stop_it_while_it_saves(running: Any, log: Path) -> None:
    login = running("replaces slowly")
    wait_for(lambda: login.run.view().question)
    assert login.run.answer(ASKED, True)
    wait_for(lambda: {"answer": "y\n"} in said(log))
    login.run.cancel()
    assert login.end().signed_in
    assert {"saved": True} in said(log)


def test_a_browser_that_writes_after_the_question(running: Any) -> None:
    login = running("replaces noisily")
    wait_for(lambda: login.run.view().question)
    assert login.run.answer(ASKED, True)
    assert login.end().signed_in


@pytest.mark.parametrize("mode", ["unknown", "unknown arrow"])
def test_an_unknown_question_gets_no_answer(running: Any, log: Path, mode: str) -> None:
    assert running(mode).end().problem is Problem.FAILED
    assert said(log)[1] == {"answer": ""}


def test_a_failure_is_not_logged_word_for_word(
    running: Any, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="icedepot"):
        assert running("fails").end().problem is Problem.FAILED
    assert "exit code 254" in caplog.text
    assert "AccessDenied" not in caplog.text and "signin" not in caplog.text


def test_cancel_stops_the_command(running: Any, log: Path) -> None:
    login = running("waits")
    wait_for(lambda: login.run.view().page)
    login.run.cancel()
    assert login.end().problem is Problem.CANCELLED
    assert not alive(int(str(said(log)[0]["pid"])))


def test_cancel_while_the_question_waits(running: Any, log: Path) -> None:
    login = running("replaces")
    wait_for(lambda: login.run.view().question)
    login.run.cancel()
    found = login.end()
    assert found.problem is Problem.CANCELLED and found.question is None
    assert not login.run.answer(ASKED, True)


def test_it_does_not_wait_for_ever(running: Any) -> None:
    assert running("waits", limit=0.5).end().problem is Problem.TIMED_OUT


@pytest.mark.parametrize(("seconds", "problem"), [(599, Problem.FAILED), (601, Problem.TIMED_OUT)])
def test_the_command_gives_up_by_itself(
    running: Any, log: Path, seconds: float, problem: Problem
) -> None:
    now = [0.0]
    login = running("gives up", clock=lambda: now[0])
    wait_for(lambda: login.run.view().page)
    now[0] = seconds
    (log.parent / "cli.log.end").touch()
    assert login.end().problem is problem


def test_a_command_that_cannot_start(tmp_path: Path) -> None:
    cli = aws_login.Cli((str(tmp_path / "missing"),), (2, 44, 7))
    assert LoginRun(cli, "eu-west-3").run() == View(running=False, problem=Problem.FAILED)


@pytest.mark.parametrize(
    "region", ["", "mars-1", "eu-west-3 --profile x", "--profile", "cn-north-1"]
)
def test_only_regions_of_the_list(tmp_path: Path, region: str) -> None:
    with pytest.raises(ValueError, match="region"):
        LoginRun(stand_in(tmp_path, "works"), region)
    with pytest.raises(config.ConfigError):
        aws_login.keep_region(region)


@pytest.mark.parametrize(
    ("text", "page"),
    [
        (f"open:\n\n{PAGE}\n", PAGE),
        (PAGE, ""),  # perhaps not all of it yet
        (
            "https://signin.aws.amazon.com/v1/authorize?a=b \n",
            "https://signin.aws.amazon.com/v1/authorize?a=b",
        ),
        ("https://signin.aws.amazon.com.example.com/v1/authorize?a=b\n", ""),
        ("https://example.com/signin.aws.amazon.com/v1\n", ""),
        ("http://signin.aws.amazon.com/v1/authorize\n", ""),
        ("https://signin.s3.amazonaws.com/v1/authorize?a=b\n", ""),  # could be a bucket
        ("javascript:alert(1)//https://signin.example.com/x\n", ""),
    ],
)
def test_only_a_page_of_aws_is_offered(tmp_path: Path, text: str, page: str) -> None:
    run = LoginRun(stand_in(tmp_path, "works"), "eu-west-3")
    run._learn(text)
    assert run.view().page == page


# The AWS CLI.


@pytest.mark.parametrize(
    ("answer", "version", "enough"),
    [
        ("aws-cli/2.44.7 Python/3.14.10 Linux/6.18 exe/x86_64", (2, 44, 7), True),
        ("aws-cli/2.32.0 Python/3.13.9 Darwin/25.1.0 exe/arm64", (2, 32, 0), True),
        ("aws-cli/2.31.39 Python/3.13.7 Windows/11 exe/AMD64", (2, 31, 39), False),
        ("aws-cli/1.44.2 Python/3.12.3 Linux/6.8", (1, 44, 2), False),
    ],
)
def test_version(
    tmp_path: Path, log: Path, answer: str, version: tuple[int, int, int], enough: bool
) -> None:
    found = aws_login.read_version(stand_in(tmp_path, answer).command)
    assert found is not None and found.version == version and found.new_enough is enough


def test_not_the_aws_cli(tmp_path: Path) -> None:
    assert aws_login.read_version(stand_in(tmp_path, "aws 1.0").command) is None
    assert aws_login.read_version((str(tmp_path / "missing"),)) is None


def test_a_version_that_never_comes(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(*_: object, **__: object) -> None:
        raise subprocess.TimeoutExpired("aws", 1)

    monkeypatch.setattr(subprocess, "run", run)
    assert aws_login.read_version(("aws",)) is None


def program(folder: Path, name: str = "aws") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_places(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aws_login, "_USUAL_PLACES", {"linux": (str(tmp_path / "usual" / "aws"),)})
    monkeypatch.setattr(aws_login.shutil, "which", lambda name: None)
    assert aws_login.places("linux") == [] and aws_login.installed() is None
    usual = program(tmp_path / "usual")
    assert aws_login.places("linux") == [str(usual)]
    on_path = program(tmp_path / "bin")
    monkeypatch.setattr(aws_login.shutil, "which", lambda name: str(on_path))
    assert aws_login.places("linux") == [str(on_path), str(usual)]


def test_places_never_takes_a_program_of_the_current_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(aws_login, "_USUAL_PLACES", {})
    here = program(tmp_path / "here", "aws.exe")
    monkeypatch.chdir(here.parent)
    asked: list[str] = []
    for found in ("aws.exe", str(here)):
        monkeypatch.setattr(
            aws_login.shutil, "which", lambda name, found=found: asked.append(name) or found
        )
        assert aws_login.places("win32") == []
    assert asked == ["aws.exe", "aws.exe"]  # never aws.cmd, which a shell would run


def test_the_first_cli_that_can_sign_in_is_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    versions = {"/a": (1, 44, 2), "/b": None, "/c": (2, 44, 7), "/d": (2, 40, 0)}

    def read(command: tuple[str, ...]) -> aws_login.Cli | None:
        version = versions[command[0]]
        return aws_login.Cli(command, version) if version is not None else None

    monkeypatch.setattr(aws_login, "read_version", read)
    for found, taken in (("abcd", "/c"), ("ba", "/a"), ("b", None)):
        monkeypatch.setattr(aws_login, "places", lambda found=found: [f"/{one}" for one in found])
        cli = aws_login.installed()
        assert (cli.command[0] if cli is not None else None) == taken


# Regions and the profile.


def test_regions() -> None:
    found = aws_login.regions()
    assert found["us-east-1"] == "US East (N. Virginia)" and "eu-west-3" in found
    assert not [code for code in found if code.startswith(("cn-", "us-gov-", "us-iso"))]


def test_regions_need_no_profile(aws_files: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_PROFILE", "icedepot")  # it does not exist yet
    aws_login.regions.cache_clear()
    assert "eu-west-3" in aws_login.regions()
    aws_login.regions.cache_clear()
    (aws_files / "aws-config").write_text("no settings at all", encoding="utf-8")
    assert "eu-west-3" in aws_login.regions()


@pytest.mark.parametrize(
    ("version", "settings", "through"),
    [
        ((2, 38, 0), "us-east-1", "us-east-1"),  # renewed there, so made there
        ((2, 38, 0), "", "eu-west-3"),
        ((2, 38, 0), "cn-north-1", "eu-west-3"),
        ((2, 39, 0), "us-east-1", "eu-west-3"),  # the AWS CLI notes the region
    ],
)
def test_region_to_sign_in_through(
    version: tuple[int, int, int], settings: str, through: str
) -> None:
    cli = aws_login.Cli(("aws",), version)
    profile = aws_login.Profile(region=settings or None)
    assert aws_login.sign_in_region(cli, profile, "eu-west-3") == through


def test_keep_region_also_when_it_is_the_usual_one(aws_files: Path) -> None:
    aws_login.keep_region("us-east-1")
    assert aws_login.known_region(aws_login.read_profile()) == "us-east-1"


def test_known_region(aws_files: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def known() -> str | None:
        return aws_login.known_region(aws_login.read_profile())

    assert known() is None
    (aws_files / "aws-config").write_text("[default]\nregion = eu-west-1\n", encoding="utf-8")
    assert known() == "eu-west-1"
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")
    assert known() == "eu-west-2"
    config.save(config.Settings(region="eu-west-3"))
    assert known() == "eu-west-3"
    config.save(config.Settings(region="eu-north-9"))
    assert known() is None


def test_keep_region_only_when_it_changes_something(aws_files: Path) -> None:
    (aws_files / "aws-config").write_text("[default]\nregion = eu-west-1\n", encoding="utf-8")
    aws_login.keep_region("eu-west-1")
    assert config.load().region is None
    aws_login.keep_region("eu-west-3")
    assert config.load().region == "eu-west-3"
    aws_login.keep_region("eu-west-1")
    assert config.load().region == "eu-west-1"


def test_keep_region_against_the_environment(
    aws_files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (aws_files / "aws-config").write_text("[default]\nregion = eu-west-1\n", encoding="utf-8")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-2")  # wins over the profile
    aws_login.keep_region("eu-west-1")
    assert config.load().region == "eu-west-1"


@pytest.mark.parametrize(
    ("lines", "kind"),
    [
        (f"login_session = {OLD}", ""),
        ("region = eu-west-3", ""),
        ("sso_session = x\nsso_account_id = 123456789012", "IAM Identity Center"),
        ("role_arn = arn:aws:iam::123456789012:role/x\nsource_profile = y", "assumed role"),
        ("credential_process = /bin/x", "credential process"),
        ("aws_access_key_id = x\naws_secret_access_key = hidden", "access key"),
    ],
)
def test_profile(aws_files: Path, lines: str, kind: str) -> None:
    (aws_files / "aws-config").write_text(f"[default]\n{lines}\n", encoding="utf-8")
    found = aws_login.read_profile()
    assert found.name == "default" and found.other_kind == kind
    assert found.session == (OLD if "login_session" in lines else None)
    assert "hidden" not in repr(found)


def test_keys_of_the_credentials_file_and_of_the_environment(
    aws_files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = "[default]\naws_access_key_id = x\naws_secret_access_key = hidden\n"
    (aws_files / "aws-credentials").write_text(keys, encoding="utf-8")
    assert aws_login.read_profile().other_kind == "access key"
    monkeypatch.setenv("AWS_PROFILE", "mine")
    found = aws_login.read_profile()  # `aws login` makes the profile when it is not there yet
    assert (found.name, found.other_kind) == ("mine", "")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    assert aws_login.read_profile().other_kind == "access key"


def test_person() -> None:
    assert aws_login.person(OLD) == "someone (AWS account 123456789012)"
    assert "123456789012" in aws_login.person("arn:aws:iam::123456789012:root")
    assert aws_login.person("odd")


def test_a_sign_in_without_a_region_can_renew_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str | None] = []

    class Session(boto3.session.Session):
        def get_credentials(self) -> None:
            seen.append(self.region_name)

    monkeypatch.setattr(boto3.session, "Session", Session)
    assert auth.connect(settings=config.Settings(region="eu-west-3")).region == "eu-west-3"
    assert seen == ["eu-west-3"]


# --- Signing out ---------------------------------------------------------------------


def out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str = "works", *more: str
) -> tuple[bool, Path]:
    token = signed_in(monkeypatch, *more)
    profile = aws_login.read_profile()
    assert aws_login.signed_in_here(profile)
    return aws_login.sign_out(stand_in(tmp_path, mode), profile), token


def test_signs_out_of_the_one_profile(
    tmp_path: Path, log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = token_file(OLD)
    other.parent.mkdir(parents=True, exist_ok=True)
    other.touch()
    gone, token = out(tmp_path, monkeypatch, "works", "[profile b]", f"login_session = {OLD}")
    assert gone and not token.exists() and other.exists()
    [run] = said(log)
    assert run["arguments"] == ["logout", "--profile=default", "--color", "off"]
    assert run["tty"] is False and run["prompt"] == "off"
    assert not aws_login.signed_in_here(aws_login.read_profile())


def test_the_profile_of_the_environment(
    tmp_path: Path, log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_PROFILE", "my archive")
    signed_in(monkeypatch, profile="'my archive'")
    assert aws_login.sign_out(stand_in(tmp_path, "works"), aws_login.read_profile())
    assert said(log)[0]["arguments"][1] == "--profile=my archive"  # type: ignore[index]


def test_a_sign_in_that_another_program_saved_again(
    tmp_path: Path, log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone, token = out(tmp_path, monkeypatch, "logout and renewed")
    assert gone and not token.exists() and len(said(log)) == 2


def test_a_logout_that_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    gone, token = out(tmp_path, monkeypatch, "logout fails")
    assert not gone and token.exists()
    assert "aws logout ended with exit code 255" in caplog.text


def test_a_logout_that_cannot_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    signed_in(monkeypatch)
    nowhere = aws_login.Cli((str(tmp_path / "gone"),), (2, 44, 7))
    assert not aws_login.sign_out(nowhere, aws_login.read_profile())


def test_nobody_signed_in_here(monkeypatch: pytest.MonkeyPatch) -> None:
    assert not aws_login.signed_in_here(aws_login.read_profile())
    signed_in(monkeypatch).unlink()  # the settings still name who was
    profile = aws_login.read_profile()
    assert profile.session == NEW and not aws_login.signed_in_here(profile)


def test_profiles_that_share_the_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    signed_in(monkeypatch, *(f"[profile {n}]\nlogin_session = {NEW}" for n in ("work", "home")))
    assert aws_login.read_profile().shared_with == ("home", "work")
