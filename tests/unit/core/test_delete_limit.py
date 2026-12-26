# SPDX-License-Identifier: Apache-2.0
"""How old the MFA sign-in may be for a delete: specs/delete-sign-in. Moto and botocore's Stubber
only. Whether AWS's rules hold is in tests/unit/setup_stack/test_delete_sign_in.py."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.parsers import ResponseParserError
from botocore.stub import Stubber
from moto import mock_aws

from icedepot.core import delete_limit, sign_in
from icedepot.core.delete_limit import SESSION, Limit, State

ARN = "arn:aws:iam::123456789012:user/icedepot"
ROOT = "arn:aws:iam::123456789012:root"


@pytest.fixture
def iam() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("iam", region_name="us-east-1")
        client.create_user(UserName="icedepot", Tags=[{"Key": "team", "Value": "photos"}])
        yield client


@pytest.fixture
def stub() -> Iterator[tuple[Any, Stubber]]:
    keys = {"aws_access_key_id": "testing", "aws_secret_access_key": "testing"}
    client = boto3.client("iam", region_name="us-east-1", **keys)
    with Stubber(client) as stubber:
        yield client, stubber


class Offline:
    def __getattr__(self, _name: str) -> Any:
        def call(**_: Any) -> Any:
            raise EndpointConnectionError(endpoint_url="https://iam.amazonaws.com")

        return call


def test_no_choice_yet_is_one_day(iam: Any) -> None:
    assert delete_limit.read(iam, ARN) == Limit(State.KNOWN, "1")


@pytest.mark.parametrize("choice", delete_limit.CHOICES)
def test_a_choice_is_kept_in_aws(iam: Any, choice: str) -> None:
    assert delete_limit.choose(iam, ARN, choice) == Limit(State.KNOWN, choice)
    assert delete_limit.read(iam, ARN) == Limit(State.KNOWN, choice)
    tags = {t["Key"]: t["Value"] for t in iam.list_user_tags(UserName="icedepot")["Tags"]}
    assert tags == {"team": "photos", delete_limit.TAG: choice}


def test_capital_letters_in_the_name_of_the_tag_do_not_matter_as_in_aws(iam: Any) -> None:
    tag = {"Key": "Icedepot-Delete-Sign-In", "Value": "session"}
    iam.tag_user(UserName="icedepot", Tags=[tag])
    assert delete_limit.read(iam, ARN) == Limit(State.KNOWN, "session")


def test_an_unknown_value_counts_as_one_day_as_in_aws(iam: Any) -> None:
    iam.tag_user(UserName="icedepot", Tags=[{"Key": delete_limit.TAG, "Value": "3650"}])
    assert delete_limit.read(iam, ARN) == Limit(State.KNOWN, "1")


@pytest.mark.parametrize("choice", ["", "0", "2", "90", "Session", "1 day"])
def test_not_a_choice(choice: str) -> None:
    with pytest.raises(delete_limit.NotAChoice, match="1, 3, 7, 14, 30, session"):
        delete_limit.choose(None, ARN, choice)


def test_a_setup_without_the_choice(stub: tuple[Any, Stubber]) -> None:
    client, stubber = stub
    for _ in range(2):
        stubber.add_client_error("list_user_tags", "AccessDenied")
    assert delete_limit.read(client, ARN) == delete_limit.OLD_SETUP
    with pytest.raises(delete_limit.NeedsUpdate, match="last 12 hours"):
        delete_limit.choose(client, ARN, "7")  # and no TagUser


def test_a_sign_in_that_is_too_old_to_change_it(stub: tuple[Any, Stubber]) -> None:
    client, stubber = stub
    stubber.add_response("list_user_tags", {"Tags": [], "IsTruncated": False})
    stubber.add_client_error("tag_user", "AccessDenied")
    with pytest.raises(delete_limit.NeedsNewSignIn, match="last 15 minutes"):
        delete_limit.choose(client, ARN, "7")


def test_no_answer(stub: tuple[Any, Stubber]) -> None:
    client, stubber = stub
    stubber.add_client_error("list_user_tags", "Throttling")
    assert delete_limit.read(client, ARN) == delete_limit.UNKNOWN
    assert delete_limit.read(Offline(), ARN) == delete_limit.UNKNOWN
    with pytest.raises(delete_limit.LimitError, match="did not answer"):
        delete_limit.choose(Offline(), ARN, "7")
    stubber.add_response("list_user_tags", {"Tags": [], "IsTruncated": False})
    stubber.add_client_error("tag_user", "Throttling")
    with pytest.raises(delete_limit.LimitError, match="did not answer"):
        delete_limit.choose(client, ARN, "7")


def test_an_answer_that_is_not_from_aws() -> None:
    class Hotel:
        def list_user_tags(self, **_: Any) -> Any:
            raise ResponseParserError("a page of the hotel")

        tag_user = list_user_tags

    assert delete_limit.read(Hotel(), ARN) == delete_limit.UNKNOWN
    with pytest.raises(delete_limit.LimitError, match="did not answer"):
        delete_limit.choose(Hotel(), ARN, "7")


def test_only_for_an_iam_user() -> None:
    assert delete_limit.read(None, ROOT) == delete_limit.UNKNOWN
    with pytest.raises(delete_limit.LimitError, match="IceDepot user"):
        delete_limit.choose(None, ROOT, "7")


@pytest.mark.parametrize(
    ("limit", "words"),
    [
        (Limit(State.KNOWN, "1"), "a sign-in with MFA in the last 24 hours."),
        (Limit(State.KNOWN, "14"), "a sign-in with MFA in the last 14 days."),
        (Limit(State.KNOWN, SESSION), "a sign-in made with MFA."),
        (delete_limit.UNKNOWN, "a recent sign-in with MFA."),
        (delete_limit.OLD_SETUP, "a sign-in with MFA in the last 12 hours."),
    ],
)
def test_a_refused_delete_says_why(limit: Limit, words: str) -> None:
    text = delete_limit.refusal(limit)
    assert words in text and "Sign in again" in text
    assert delete_limit.is_refusal(text)
    assert ("update your AWS setup" in text) is (limit == delete_limit.OLD_SETUP)


def test_when_the_sign_in_ends_first() -> None:
    default, ninety = sign_in.Duration(None), sign_in.Duration(90 * sign_in.DAY)
    assert delete_limit.ends_sooner("1", default)
    assert not delete_limit.ends_sooner("1", sign_in.Duration(sign_in.DAY))
    assert not delete_limit.ends_sooner("30", ninety)
    assert not delete_limit.ends_sooner(SESSION, default)
    assert not delete_limit.ends_sooner("30", None)
