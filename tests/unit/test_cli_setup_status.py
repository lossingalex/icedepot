# SPDX-License-Identifier: Apache-2.0
"""`icedepot setup aws` and `icedepot status`: specs/command-line and specs/aws-setup-stack.

No AWS call: setup makes none, and status gets a fake overview.
"""

import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from icedepot import setup_guide
from icedepot.cli import main as cli
from icedepot.core import catalog, config, marker, sign_in, status, totals
from icedepot.core.auth import SignIn
from tests import browse_fixtures, fakes

runner = CliRunner()


def test_help_lists_setup_and_status() -> None:
    result = runner.invoke(cli.app, ["--help"])
    assert result.exit_code == 0
    assert "setup" in result.output
    assert "status" in result.output


def test_setup_aws_saves_the_template_and_prints_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(cli.app, ["setup", "aws"], input="")
    assert result.exit_code == 0, result.output
    saved = tmp_path / setup_guide.TEMPLATE_NAME
    assert saved.read_bytes() == setup_guide.template_bytes()
    for step in setup_guide.steps():
        assert step.title in result.output
    warning = result.output.index(f"Warning: {setup_guide.FREE_PLAN_TITLE}.")
    assert warning < result.output.index(f"1. {setup_guide.steps()[0].title}")
    assert setup_guide.FREE_PLAN in result.output
    assert setup_guide.NEW_ACCOUNT in result.output
    assert setup_guide.AWS_PLANS in result.output
    assert setup_guide.AWS_SIGN_UP in result.output
    assert "password" in result.output  # only to say it is never asked for
    assert "Password:" not in result.output
    again = result.output.index("Do not create it again")
    assert again < warning and setup_guide.UPDATE_SETUP in result.output


def test_setup_aws_never_overwrites(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    existing = tmp_path / setup_guide.TEMPLATE_NAME
    existing.write_text("mine", encoding="utf-8")
    result = runner.invoke(cli.app, ["setup", "aws"])
    assert result.exit_code == 1
    assert "already exists" in result.output
    assert existing.read_text(encoding="utf-8") == "mine"


def test_setup_aws_output_and_region(tmp_path: Path) -> None:
    config.save(config.Settings(account_id=fakes.ACCOUNT))
    target = tmp_path / "custom.yaml"
    result = runner.invoke(
        cli.app, ["setup", "aws", "--region", "eu-west-3", "--output", str(target)]
    )
    assert result.exit_code == 0, result.output
    assert target.exists()
    assert config.load() == config.Settings(region="eu-west-3", account_id=fakes.ACCOUNT)


def test_setup_aws_rejects_a_bad_region(tmp_path: Path) -> None:
    target = tmp_path / "t.yaml"
    result = runner.invoke(cli.app, ["setup", "aws", "--region", "Mars", "--output", str(target)])
    assert result.exit_code == 1
    assert "not an AWS region" in result.output
    assert not target.exists()
    assert config.load().region is None


def test_setup_aws_makes_no_aws_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import boto3

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("setup aws must not call AWS")

    monkeypatch.setattr(boto3, "Session", refuse)
    monkeypatch.setattr(boto3, "client", refuse)
    result = runner.invoke(cli.app, ["setup", "aws", "--output", str(tmp_path / "t.yaml")])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    ("provider", "code", "expected"),
    [
        (fakes.overview(SignIn.READY, fakes.all_ok()), 0, "Your bucket is healthy."),
        (fakes.overview(SignIn.READY, fakes.one_problem()), 1, "[Problem] Public access"),
        (fakes.overview(SignIn.NOT_SIGNED_IN), 1, "Not signed in to AWS."),
        (fakes.overview(SignIn.OFFLINE), 1, "cannot be reached"),
        (fakes.overview(SignIn.ROOT), 1, "root user"),
        (fakes.overview(SignIn.SETUP_MISSING), 1, "setup is not done"),
        (fakes.overview(SignIn.SETUP_MISSING), 1, setup_guide.USER_NAME_CHANGED),
    ],
)
def test_status(
    monkeypatch: pytest.MonkeyPatch, provider: fakes.OverviewFactory, code: int, expected: str
) -> None:
    monkeypatch.setattr(status, "overview", provider)
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == code, result.output
    assert expected in result.output


def test_status_not_signed_in_prints_sign_in_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(SignIn.NOT_SIGNED_IN))
    result = runner.invoke(cli.app, ["status"])
    assert "aws login" in result.output


def test_status_ready_prints_account_and_bucket(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(SignIn.READY, fakes.all_ok()))
    result = runner.invoke(cli.app, ["status"])
    assert fakes.ACCOUNT in result.output
    assert f"icedepot-{fakes.ACCOUNT}-{fakes.REGION}" in result.output


def test_status_shows_a_90_day_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = fakes.overview(SignIn.READY, fakes.all_ok(), duration=sign_in.Duration(7_776_000))
    monkeypatch.setattr(status, "overview", provider)
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == 0, result.output
    assert 'Your "aws login" sign-in lasts up to 90 days.' in result.output
    assert "SignInDays" not in result.output  # no advice


def test_status_advises_on_a_short_sign_in_without_failing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = fakes.overview(SignIn.READY, fakes.all_ok(), duration=sign_in.Duration(None))
    monkeypatch.setattr(status, "overview", provider)
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == 0, result.output  # a short sign-in is not a health problem
    assert "12 hours (AWS's default)" in result.output
    assert "SignInDays 90" in result.output
    assert "IAM console" in result.output
    assert "Your bucket is healthy." in result.output


def test_status_without_a_readable_duration_says_nothing_about_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(SignIn.READY, fakes.all_ok()))
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == 0
    assert "sign-in lasts" not in result.output


def write_broken_config() -> None:
    folder = config.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / config.CONFIG_FILE).write_text("region = [broken", encoding="utf-8")


def test_status_with_a_broken_config_file_is_plain() -> None:
    write_broken_config()  # the real overview stops at the settings: no AWS call
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == 1
    assert "not valid TOML" in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "Traceback" not in result.output


def test_status_with_a_missing_profile_is_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_PROFILE", "no-such-profile")
    result = runner.invoke(cli.app, ["status"])
    assert result.exit_code == 1
    assert "Not signed in to AWS." in result.output
    assert "no-such-profile" in result.output


def test_setup_aws_region_with_a_broken_config_writes_nothing(tmp_path: Path) -> None:
    write_broken_config()
    target = tmp_path / "t.yaml"
    result = runner.invoke(
        cli.app, ["setup", "aws", "--region", "eu-west-3", "--output", str(target)]
    )
    assert result.exit_code == 1
    assert "not valid TOML" in result.output
    assert not target.exists()


def test_refusing_to_overwrite_saves_no_region(tmp_path: Path) -> None:
    target = tmp_path / "t.yaml"
    target.write_text("mine", encoding="utf-8")
    result = runner.invoke(
        cli.app, ["setup", "aws", "--region", "eu-west-3", "--output", str(target)]
    )
    assert result.exit_code == 1
    assert not (config.data_dir() / config.CONFIG_FILE).exists()


def test_identical_template_is_kept_and_region_saved(tmp_path: Path) -> None:
    target = tmp_path / "t.yaml"
    target.write_bytes(setup_guide.template_bytes())
    result = runner.invoke(
        cli.app, ["setup", "aws", "--region", "eu-west-3", "--output", str(target)]
    )
    assert result.exit_code == 0, result.output
    assert "already saved" in result.output
    assert config.load().region == "eu-west-3"


def test_status_says_what_is_archived_even_signed_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(SignIn.NOT_SIGNED_IN))
    assert "Archived:" not in runner.invoke(cli.app, ["status"]).output
    with catalog.open_catalog() as cat:
        browse_fixtures.sample(cat)
        files = totals.archive_totals(cat, browse_fixtures.BUCKET).files
    assert f"Archived: {files} files, " in runner.invoke(cli.app, ["status"]).output


@pytest.mark.parametrize(
    ("mfa", "said"), [(True, "MFA is on for"), (False, "MFA is not on yet for"), (None, "")]
)
def test_status_says_whether_mfa_is_on(
    capsys: pytest.CaptureFixture[str], mfa: bool | None, said: str
) -> None:
    ready = fakes.overview(SignIn.READY, fakes.all_ok())
    assert cli.run_status(ready, mfa_on=lambda connection: mfa) == 0
    output = capsys.readouterr().out
    assert said in output if said else "MFA" not in output


@pytest.mark.parametrize(("minutes", "shown"), [(10, True), (-1, False)])
def test_status_names_who_holds_the_lock(
    capsys: pytest.CaptureFixture[str], minutes: int, shown: bool
) -> None:
    now = datetime.now(UTC)
    since, until = (marker.format_time(now + timedelta(minutes=m)) for m in (-5, minutes))
    lock = marker.Lock("0badf00d", "laptop", since, until)
    ready = replace(fakes.overview(SignIn.READY, fakes.all_ok())(), lock=lock)
    assert cli.run_status(lambda: ready, mfa_on=lambda _: None) == 0
    output = capsys.readouterr().out
    assert (
        f"The archive is locked by laptop since {marker.local_time(since)}, until" in output
    ) is shown
    assert not re.search(r"\dT\d\d:\d\d:\d\dZ", output)  # local, not UTC


def test_saving_the_region_keeps_the_setup_marks(tmp_path: Path) -> None:
    config.save(config.Settings(setup_done=("email",)))
    target = str(tmp_path / "setup.yaml")
    result = runner.invoke(cli.app, ["setup", "aws", "--region", "eu-west-3", "--output", target])
    assert result.exit_code == 0, result.output
    assert config.load() == config.Settings("eu-west-3", None, ("email",))
