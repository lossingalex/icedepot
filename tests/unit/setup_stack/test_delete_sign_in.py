# SPDX-License-Identifier: Apache-2.0
"""How old the MFA sign-in may be for IceDepotAdmin, as the template's own rules decide it
(specs/delete-sign-in, specs/aws-setup-stack). The rules are read from the template and evaluated
here, as AWS documents its operators; nothing is asked of AWS."""

from __future__ import annotations

import json
from typing import Any

import pytest
from cfnlint.decode import decode

from icedepot.core import delete_limit
from tests.bucket_policy import TEMPLATE

ACCOUNT = "123456789012"
USER = f"arn:aws:iam::{ACCOUNT}:user/icedepot"
OTHER = f"arn:aws:iam::{ACCOUNT}:user/somebody"
HOUR = 3600
DAY = 24 * HOUR
RECENT, OLD = 60, 20 * 60
TAG_KEY = f"aws:PrincipalTag/{delete_limit.TAG}"


@pytest.fixture(scope="module")
def template() -> dict[str, Any]:
    decoded, matches = decode(str(TEMPLATE))
    assert not matches
    return json.loads(json.dumps(decoded))


def resolved(value: Any, user: str = USER) -> Any:
    """The template's functions, filled in as CloudFormation does."""
    if isinstance(value, list):
        return [resolved(item, user) for item in value]
    if not isinstance(value, dict):
        return value
    if value == {"Fn::GetAtt": ["EverydayUser", "Arn"]}:
        return user
    if value == {"Ref": "AWS::AccountId"}:
        return ACCOUNT
    if "Fn::Sub" in value:
        text = value["Fn::Sub"].replace("${AWS::Partition}", "aws")
        text = text.replace("${AWS::AccountId}", ACCOUNT).replace("${AWS::Region}", "eu-west-1")
        return text.replace("${!aws:username}", user.rpartition("/")[2])
    return {key: resolved(item, user) for key, item in value.items()}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def holds(operator: str, key: str, wanted: Any, context: dict[str, Any]) -> bool:
    """One condition. A key that is not there fails, except with IfExists and ForAllValues."""
    if operator == "ForAllValues:StringEquals":
        return all(value in as_list(wanted) for value in context.get(key, []))
    if operator.endswith("IfExists"):
        if key not in context:
            return True
        operator = operator.removesuffix("IfExists")
    if key not in context:
        return False
    have = context[key]
    if operator == "NumericLessThan":
        return bool(have < int(wanted))
    if operator == "NumericGreaterThanEquals":
        return bool(have >= int(wanted))
    assert operator in {"Bool", "StringEquals"}
    return str(have) in as_list(wanted)


def decision(statements: list[dict[str, Any]], action: str, context: dict[str, Any]) -> bool:
    """Whether the statements allow the action: an Allow holds and no Deny does."""
    effects = set()
    for statement in statements:
        if action not in as_list(statement["Action"]):
            continue
        if "Principal" in statement:
            arns = as_list(statement["Principal"]["AWS"])
            if context["arn"] not in arns and f"arn:aws:iam::{ACCOUNT}:root" not in arns:
                continue
        elif not any(r in ("*", context["resource"]) for r in as_list(statement["Resource"])):
            continue
        conditions = statement.get("Condition", {})
        if all(
            holds(operator, key, wanted, context)
            for operator, keys in conditions.items()
            for key, wanted in keys.items()
        ):
            effects.add(statement["Effect"])
    return effects == {"Allow"}


def signed_in(age: int | None, **more: Any) -> dict[str, Any]:
    """A sign-in with MFA ``age`` seconds ago; None: without MFA."""
    mfa = {"aws:MultiFactorAuthPresent": "false"}
    if age is not None:
        mfa = {"aws:MultiFactorAuthPresent": "true", "aws:MultiFactorAuthAge": age}  # type: ignore[dict-item]
    return {"arn": USER, "resource": USER, **mfa, **more}


# --- the switch to IceDepotAdmin --------------------------------------------------------------


def admin(template: dict[str, Any], context: dict[str, Any]) -> bool:
    role = template["Resources"]["AdminRole"]["Properties"]
    trust = resolved(role["AssumeRolePolicyDocument"]["Statement"])
    return decision(trust, "sts:AssumeRole", context)


@pytest.mark.parametrize("days", delete_limit.DAYS)
def test_each_number_of_days(template: dict[str, Any], days: int) -> None:
    tag = {TAG_KEY: str(days)}
    assert admin(template, signed_in(days * DAY - 1, **tag))
    assert not admin(template, signed_in(days * DAY, **tag))
    assert not admin(template, signed_in(None, **tag))


def test_as_long_as_the_sign_in(template: dict[str, Any]) -> None:
    tag = {TAG_KEY: delete_limit.SESSION}
    assert admin(template, signed_in(89 * DAY, **tag))
    assert not admin(template, signed_in(None, **tag))
    assert not admin(template, {"arn": USER, **tag})  # an access key: no MFA keys at all


@pytest.mark.parametrize("value", [None, "", "2", "90", "Session", "*"])
def test_no_tag_or_an_unknown_one_is_one_day(template: dict[str, Any], value: str | None) -> None:
    tag = {} if value is None else {TAG_KEY: value}
    assert admin(template, signed_in(DAY - 1, **tag))
    assert not admin(template, signed_in(DAY, **tag))


@pytest.mark.parametrize("choice", delete_limit.CHOICES)
def test_the_choice_is_for_the_icedepot_user_only(template: dict[str, Any], choice: str) -> None:
    tag = {TAG_KEY: choice}
    assert not admin(template, {**signed_in(DAY, **tag), "arn": OTHER})
    assert admin(template, {**signed_in(HOUR, **tag), "arn": OTHER})


@pytest.mark.parametrize("days", delete_limit.DAYS)
def test_a_sign_in_without_an_age_is_refused(template: dict[str, Any], days: int) -> None:
    no_age = {"arn": USER, "aws:MultiFactorAuthPresent": "true", TAG_KEY: str(days)}
    assert not admin(template, no_age)


def test_the_role_can_only_be_switched_to(template: dict[str, Any]) -> None:
    trust = template["Resources"]["AdminRole"]["Properties"]["AssumeRolePolicyDocument"]
    assert {a for s in trust["Statement"] for a in as_list(s["Action"])} == {"sts:AssumeRole"}


def test_every_choice_of_the_app_is_in_the_template(template: dict[str, Any]) -> None:
    trust = template["Resources"]["AdminRole"]["Properties"]["AssumeRolePolicyDocument"]
    tags = [
        s["Condition"]["StringEquals"][TAG_KEY]
        for s in trust["Statement"]
        if "StringEquals" in s["Condition"]
    ]
    assert [delete_limit.DEFAULT, *tags] == list(delete_limit.CHOICES)


def test_the_rules_fit_in_what_aws_takes(template: dict[str, Any]) -> None:
    """2,048 characters for a trust policy, and for all inline policies of a user, with the longest
    user name. AWS does not count spaces in the policies of a user, and does not say for a trust
    policy: that one fits with spaces too for names of up to 54 letters."""
    longest = f"arn:aws:iam::{ACCOUNT}:user/{'u' * 64}"
    role = template["Resources"]["AdminRole"]["Properties"]["AssumeRolePolicyDocument"]
    user = template["Resources"]["EverydayUser"]["Properties"]["Policies"]
    for documents in ([role], [policy["PolicyDocument"] for policy in user]):
        text = "".join(json.dumps(resolved(d, longest), separators=(",", ":")) for d in documents)
        assert len(text) <= 2048
    usual = f"arn:aws:iam::{ACCOUNT}:user/{'u' * 54}"
    assert len(json.dumps(resolved(role, usual))) <= 2048


# --- changing the choice ----------------------------------------------------------------------


def policy(template: dict[str, Any], name: str) -> list[dict[str, Any]]:
    document = template["Resources"][name]["Properties"]["PolicyDocument"]
    return list(resolved(document["Statement"]))


def tagging(age: int | None, key: str = delete_limit.TAG, value: str = "7") -> dict[str, Any]:
    return signed_in(age, **{f"aws:RequestTag/{key}": value, "aws:TagKeys": [key]})


def test_a_new_mfa_sign_in_changes_the_choice(template: dict[str, Any]) -> None:
    rules = policy(template, "DeleteSignInPolicy")
    for choice in delete_limit.CHOICES:
        assert decision(rules, "iam:TagUser", tagging(RECENT, value=choice))
    # A copied sign-in is older, and one made without the code has no MFA: neither can.
    assert not decision(rules, "iam:TagUser", tagging(delete_limit.CHANGE_MINUTES * 60))
    assert not decision(rules, "iam:TagUser", tagging(OLD))
    assert not decision(rules, "iam:TagUser", tagging(None))


def test_only_this_tag_with_a_known_value_on_the_user_itself(template: dict[str, Any]) -> None:
    rules = policy(template, "DeleteSignInPolicy")
    assert not decision(rules, "iam:TagUser", tagging(RECENT, value="3650"))
    assert not decision(rules, "iam:TagUser", tagging(RECENT, key="team"))
    both = {**tagging(RECENT), "aws:RequestTag/team": "x"}
    both["aws:TagKeys"] = [delete_limit.TAG, "team"]
    assert not decision(rules, "iam:TagUser", both)
    assert not decision(rules, "iam:TagUser", {**tagging(RECENT), "resource": OTHER})
    assert not decision(rules, "iam:UntagUser", tagging(RECENT))


@pytest.mark.parametrize("action", ["iam:TagUser", "iam:UntagUser"])
def test_another_policy_cannot_open_it_again(template: dict[str, Any], action: str) -> None:
    wide = {"Effect": "Allow", "Action": action, "Resource": "*"}
    rules = [*policy(template, "DeleteSignInPolicy"), wide]
    assert decision(rules, action, tagging(RECENT))
    assert not decision(rules, action, tagging(OLD))
    assert not decision(rules, action, tagging(None))
    assert not decision(rules, action, {"arn": USER, "resource": USER})  # an access key


def test_each_rule_about_the_tag_holds_alone(template: dict[str, Any]) -> None:
    """The Allow and both Denys ask for the new sign-in, each by itself, as for MFA devices."""
    rules = {s["Sid"]: s for s in policy(template, "DeleteSignInPolicy")}
    limit = str(delete_limit.CHANGE_MINUTES * 60)
    assert rules.pop("ReadOwnChoice")["Action"] == "iam:ListUserTags"
    assert rules.pop("ChooseDeleteSignIn")["Condition"] == {
        "Bool": {"aws:MultiFactorAuthPresent": "true"},
        "NumericLessThan": {"aws:MultiFactorAuthAge": limit},
        "StringEquals": {f"aws:RequestTag/{delete_limit.TAG}": list(delete_limit.CHOICES)},
        "ForAllValues:StringEquals": {"aws:TagKeys": [delete_limit.TAG]},
    }
    # IfExists: a session without the key (no MFA at all) is denied too.
    denied = {
        "NoTagsWithoutMfa": {"BoolIfExists": {"aws:MultiFactorAuthPresent": "false"}},
        "NoTagsWithOldMfa": {"NumericGreaterThanEqualsIfExists": {"aws:MultiFactorAuthAge": limit}},
    }
    assert set(rules) == set(denied)
    for name, condition in denied.items():
        assert rules[name]["Condition"] == condition
        assert rules[name]["Effect"] == "Deny" and rules[name]["Resource"] == "*"
        assert set(rules[name]["Action"]) == {"iam:TagUser", "iam:UntagUser"}


def test_reading_the_choice_needs_no_mfa(template: dict[str, Any]) -> None:
    assert decision(policy(template, "DeleteSignInPolicy"), "iam:ListUserTags", signed_in(None))


# --- looking at the bucket in the S3 console ----------------------------------------------------


def test_the_user_sees_the_names_in_the_bucket_and_no_more(template: dict[str, Any]) -> None:
    bucket = f"arn:aws:s3:::icedepot-{ACCOUNT}-eu-west-1"
    rules = policy(template, "LookAtTheBucketPolicy")
    here = signed_in(None, **{"aws:ResourceAccount": ACCOUNT}) | {"resource": bucket}
    assert decision(rules, "s3:ListBucket", here)
    assert decision(rules, "s3:GetBucketLocation", here)
    assert decision(rules, "s3:ListAllMyBuckets", {**here, "resource": "*"})
    assert not decision(rules, "s3:ListBucket", {**here, "resource": "arn:aws:s3:::other"})
    assert not decision(rules, "s3:ListBucket", {**here, "aws:ResourceAccount": "210987654321"})
    actions = {a for s in rules for a in as_list(s["Action"])}
    assert actions == {"s3:ListAllMyBuckets", "s3:ListBucket", "s3:GetBucketLocation"}


def test_looking_gives_nothing_that_the_everyday_role_does_not(template: dict[str, Any]) -> None:
    """A copied sign-in can switch to IceDepotUser already, so it gains nothing."""
    [role] = template["Resources"]["UserRole"]["Properties"]["Policies"]
    everyday = {a for s in role["PolicyDocument"]["Statement"] for a in as_list(s["Action"])}
    looking = policy(template, "LookAtTheBucketPolicy")
    assert {a for s in looking for a in as_list(s["Action"])} <= everyday
