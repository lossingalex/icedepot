# SPDX-License-Identifier: Apache-2.0
"""The setup template: specs/aws-setup-stack. Read and linted, never deployed to a real account."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest
from cfnlint.api import lint_file
from cfnlint.decode import decode

from icedepot import setup_guide

TEMPLATE = Path(str(files("icedepot") / "aws" / "icedepot-setup.yaml"))


@pytest.fixture(scope="module")
def template() -> dict[str, Any]:
    decoded, matches = decode(str(TEMPLATE))
    assert not matches
    return json.loads(json.dumps(decoded))  # plain dicts and lists


def resources(template: dict[str, Any], kind: str) -> dict[str, dict[str, Any]]:
    return {name: r for name, r in template["Resources"].items() if r["Type"] == kind}


def statements(policy_holder: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for policy in policy_holder["Properties"].get("Policies", []):
        yield from policy["PolicyDocument"]["Statement"]


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def resource_text(value: Any) -> str:
    return json.dumps(value)


def test_cfn_lint_reports_nothing() -> None:
    assert [str(match) for match in lint_file(TEMPLATE)] == []


def test_bucket_settings(template: dict[str, Any]) -> None:
    [bucket] = resources(template, "AWS::S3::Bucket").values()
    props = bucket["Properties"]
    assert props["BucketName"] == {"Fn::Sub": "icedepot-${AWS::AccountId}-${AWS::Region}"}
    assert props["PublicAccessBlockConfiguration"] == {
        "BlockPublicAcls": True,
        "BlockPublicPolicy": True,
        "IgnorePublicAcls": True,
        "RestrictPublicBuckets": True,
    }
    sse = props["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
    assert sse["ServerSideEncryptionByDefault"]["SSEAlgorithm"] == "AES256"
    assert props["OwnershipControls"]["Rules"] == [{"ObjectOwnership": "BucketOwnerEnforced"}]
    assert props["VersioningConfiguration"] == {"Status": "Enabled"}
    assert bucket["DeletionPolicy"] == "Retain"


def test_lifecycle_rules(template: dict[str, Any]) -> None:
    [bucket] = resources(template, "AWS::S3::Bucket").values()
    rules = {r["Id"]: r for r in bucket["Properties"]["LifecycleConfiguration"]["Rules"]}
    assert all(r["Status"] == "Enabled" for r in rules.values())
    assert rules["icedepot-abort-incomplete-uploads"]["AbortIncompleteMultipartUpload"] == {
        "DaysAfterInitiation": 7
    }
    assert "Prefix" not in rules["icedepot-abort-incomplete-uploads"]
    assert rules["icedepot-noncurrent-data"]["Prefix"] == "data/"
    assert rules["icedepot-noncurrent-data"]["NoncurrentVersionExpiration"] == {
        "NoncurrentDays": 180
    }
    others = [
        r
        for i, r in rules.items()
        if "NoncurrentVersionExpiration" in r and i != "icedepot-noncurrent-data"
    ]
    assert {r["Prefix"] for r in others} == {
        "_thumbs/",
        "_manifests/",
        "_catalog/",
        "_restores/",
        "README.txt",
        "icedepot.json",
    }
    assert all(r["NoncurrentVersionExpiration"] == {"NoncurrentDays": 30} for r in others)
    assert rules["icedepot-expired-delete-markers"]["ExpiredObjectDeleteMarker"] is True


def test_restore_notification(template: dict[str, Any]) -> None:
    [bucket] = resources(template, "AWS::S3::Bucket").values()
    [config] = bucket["Properties"]["NotificationConfiguration"]["LambdaConfigurations"]
    assert config["Event"] == "s3:ObjectRestore:Completed"
    assert config["Filter"]["S3Key"]["Rules"] == [{"Name": "prefix", "Value": "data/"}]
    [subscription] = resources(template, "AWS::SNS::Subscription").values()
    assert subscription["Properties"]["Protocol"] == "email"
    assert subscription["Properties"]["Endpoint"] == {"Ref": "OwnerEmail"}


def test_restore_function_rights(template: dict[str, Any]) -> None:
    role = template["Resources"]["RestoreFunctionRole"]
    allowed = {}
    for statement in statements(role):
        assert statement["Effect"] == "Allow"
        for action in as_list(statement["Action"]):
            allowed.setdefault(action, []).append(resource_text(statement["Resource"]))
    assert set(allowed) == {"s3:ListBucket", "s3:GetObject", "s3:PutObject", "sns:Publish"}
    assert all("/_restores/*" in r for r in allowed["s3:PutObject"])
    # Only IceDepot's restore records: the function never reads or touches archived files.
    assert all("/_restores/*" in r for r in allowed["s3:GetObject"])
    assert not any("/data/" in r for rs in allowed.values() for r in rs)


def user_role_rules(template: dict[str, Any], role: str) -> list[dict[str, Any]]:
    return list(statements(template["Resources"][role]))


def test_everyday_role_cannot_delete_originals(template: dict[str, Any]) -> None:
    rules = user_role_rules(template, "UserRole")
    for statement in rules:
        if statement["Effect"] != "Allow":
            continue
        actions = set(as_list(statement["Action"]))
        if actions & {"s3:DeleteObject", "s3:DeleteObjectVersion", "s3:*", "*"}:
            for resource in as_list(statement["Resource"]):
                arn = resource["Fn::Sub"] if isinstance(resource, dict) else resource
                assert arn.endswith(("/_catalog/*", "/_restores/*")), arn
    denies = [s for s in rules if s["Effect"] == "Deny"]
    assert any(
        {"s3:DeleteObject", "s3:DeleteObjectVersion"} <= set(as_list(s["Action"]))
        and "/data/*" in resource_text(s["Resource"])
        for s in denies
    )


def test_everyday_role_can_run_the_health_check(template: dict[str, Any]) -> None:
    actions = {a for s in user_role_rules(template, "UserRole") for a in as_list(s["Action"])}
    assert {
        "s3:ListBucket",
        "s3:GetBucketLocation",
        "s3:GetBucketPublicAccessBlock",
        "s3:GetEncryptionConfiguration",
        "s3:GetBucketOwnershipControls",
        "s3:GetBucketVersioning",
        "s3:GetLifecycleConfiguration",
        "s3:GetBucketNotification",
        "s3:GetBucketPolicy",
    } <= actions


@pytest.mark.parametrize("role", ["UserRole", "AdminRole"])
def test_roles_read_but_never_change_the_bucket_policy(template: dict[str, Any], role: str) -> None:
    rules = user_role_rules(template, role)
    [reader] = [s for s in rules if "s3:GetBucketPolicy" in as_list(s["Action"])]
    assert reader["Effect"] == "Allow"
    assert resource_text(reader["Resource"]).endswith('${AWS::Region}"}')  # the bucket itself
    actions = {a for s in rules if s["Effect"] == "Allow" for a in as_list(s["Action"])}
    assert not actions & {"s3:PutBucketPolicy", "s3:DeleteBucketPolicy", "s3:*", "*"}


def test_bucket_policy_only_denies(template: dict[str, Any]) -> None:
    [policy] = resources(template, "AWS::S3::BucketPolicy").values()
    assert policy["Properties"]["Bucket"] == {"Ref": "ArchiveBucket"}
    document = policy["Properties"]["PolicyDocument"]
    assert document["Statement"]
    # Nothing is granted, so Block Public Access never sees a public policy.
    assert all(s["Effect"] == "Deny" for s in document["Statement"])


def test_admin_role_cannot_open_public_access(template: dict[str, Any]) -> None:
    actions = {a for s in user_role_rules(template, "AdminRole") for a in as_list(s["Action"])}
    assert "s3:PutBucketPublicAccessBlock" not in actions
    assert "s3:PutBucketPolicy" not in actions
    assert {"s3:DeleteObject", "s3:DeleteObjectVersion"} <= actions


@pytest.mark.parametrize("role", ["UserRole", "AdminRole"])
def test_roles_are_assumable_by_the_user_and_the_account(
    template: dict[str, Any], role: str
) -> None:
    props = template["Resources"][role]["Properties"]
    assert props["RoleName"] in {"IceDepotUser", "IceDepotAdmin"}
    trust = props["AssumeRolePolicyDocument"]["Statement"][0]
    principals = trust["Principal"]["AWS"]
    assert {"Fn::GetAtt": ["EverydayUser", "Arn"]} in principals
    assert {"Fn::Sub": "arn:${AWS::Partition}:iam::${AWS::AccountId}:root"} in principals


@pytest.mark.parametrize("role", ["UserRole", "AdminRole"])
def test_roles_can_list_bucket_names_only(template: dict[str, Any], role: str) -> None:
    [statement] = [
        s for s in statements(template["Resources"][role]) if s.get("Sid") == "ListBucketNames"
    ]
    assert statement == {
        "Sid": "ListBucketNames",
        "Effect": "Allow",
        "Action": "s3:ListAllMyBuckets",
        "Resource": "*",
    }
    others = [
        s for s in statements(template["Resources"][role]) if s.get("Sid") != "ListBucketNames"
    ]
    assert not any("s3:ListAllMyBuckets" in as_list(s["Action"]) for s in others)


def admin_trust(template: dict[str, Any]) -> list[dict[str, Any]]:
    return list(
        template["Resources"]["AdminRole"]["Properties"]["AssumeRolePolicyDocument"]["Statement"]
    )


def test_admin_role_needs_mfa(template: dict[str, Any]) -> None:
    trust = admin_trust(template)
    # Numeric, not NumericIfExists: a session without an MFA age is refused, like one without MFA.
    assert trust[0]["Condition"] == {
        "Bool": {"aws:MultiFactorAuthPresent": "true"},
        "NumericLessThan": {"aws:MultiFactorAuthAge": "86400"},
    }
    for statement in trust:
        assert statement["Condition"]["Bool"] == {"aws:MultiFactorAuthPresent": "true"}


def test_admin_mfa_age_matches_the_setup_steps(template: dict[str, Any]) -> None:
    limit = int(admin_trust(template)[0]["Condition"]["NumericLessThan"]["aws:MultiFactorAuthAge"])
    assert limit == setup_guide.ADMIN_MFA_MAX_AGE_HOURS * 3600
    [step] = [s for s in setup_guide.steps() if s.title.startswith("Turn on MFA")]
    assert f"in the last {setup_guide.ADMIN_MFA_MAX_AGE_HOURS} hours" in step.detail


def test_login_profile_has_no_duration_property(template: dict[str, Any]) -> None:
    # CloudFormation has no property for it: the SignInDuration custom resource sets it.
    [user] = resources(template, "AWS::IAM::User").values()
    assert set(user["Properties"]["LoginProfile"]) == {"Password", "PasswordResetRequired"}


def test_the_form_warns_about_a_name_filled_in_by_the_browser(template: dict[str, Any]) -> None:
    # AWS shows the description at the box of the user name.
    name = template["Parameters"]["UserName"]
    assert "Look at it before you go on" in name["Description"]
    assert "your browser may fill in your email here" in name["Description"]
    assert "In an update it must stay the name you already use" in name["Description"]
    assert "AWS makes a new user and yours stops working" in name["Description"]
    assert name["Default"] == "icedepot"


def test_sign_in_days_parameter(template: dict[str, Any]) -> None:
    days = template["Parameters"]["SignInDays"]
    assert days["Type"] == "String"
    assert days["Default"] == str(setup_guide.SIGN_IN_DAYS) == "90"
    pattern = re.compile(days["AllowedPattern"])
    allowed = [str(n) for n in range(91)]
    assert all(pattern.fullmatch(value) for value in allowed)
    for refused in ["91", "100", "-1", "1.5", "00", "090", "", "ninety", " 90"]:
        assert not pattern.fullmatch(refused), refused
    assert template["Conditions"]["SetSignInDuration"] == {
        "Fn::Not": [{"Fn::Equals": [{"Ref": "SignInDays"}, "0"]}]
    }


def test_sign_in_duration_resources_exist_only_when_set(template: dict[str, Any]) -> None:
    for name in ["SignInDurationFunctionRole", "SignInDurationFunction", "SignInDuration"]:
        assert template["Resources"][name]["Condition"] == "SetSignInDuration"
    assert template["Outputs"]["SignInDuration"]["Condition"] == "SetSignInDuration"
    assert template["Outputs"]["SignInDuration"]["Value"] == {
        "Fn::GetAtt": ["SignInDuration", "Result"]
    }


def test_sign_in_duration_custom_resource(template: dict[str, Any]) -> None:
    props = template["Resources"]["SignInDuration"]["Properties"]
    assert props["ServiceToken"] == {"Fn::GetAtt": ["SignInDurationFunction", "Arn"]}
    assert props["UserName"] == {"Ref": "EverydayUser"}
    assert props["Days"] == {"Ref": "SignInDays"}
    assert 0 < props["ServiceTimeout"] <= 300  # a function that never answers fails fast
    function = template["Resources"]["SignInDurationFunction"]["Properties"]
    assert function["Role"] == {"Fn::GetAtt": ["SignInDurationFunctionRole", "Arn"]}
    assert function["Timeout"] < props["ServiceTimeout"]


def test_sign_in_duration_function_rights(template: dict[str, Any]) -> None:
    role = template["Resources"]["SignInDurationFunctionRole"]["Properties"]
    [trust] = role["AssumeRolePolicyDocument"]["Statement"]
    assert trust["Principal"] == {"Service": "lambda.amazonaws.com"}
    [statement] = statements(template["Resources"]["SignInDurationFunctionRole"])
    assert statement["Effect"] == "Allow"
    assert statement["Action"] == "iam:UpdateLoginProfile"
    assert statement["Resource"] == {"Fn::GetAtt": ["EverydayUser", "Arn"]}
    assert resource_text(role["ManagedPolicyArns"]).endswith(
        'service-role/AWSLambdaBasicExecutionRole"}]'
    )


def test_everyday_user_cannot_change_its_own_sign_in_duration(template: dict[str, Any]) -> None:
    [user] = resources(template, "AWS::IAM::User").values()
    actions = {a for s in statements(user) for a in as_list(s["Action"])}
    assert "iam:UpdateLoginProfile" not in actions
    for role in ["UserRole", "AdminRole"]:
        role_actions = {
            a for s in statements(template["Resources"][role]) for a in as_list(s["Action"])
        }
        assert not any(a.startswith("iam:") for a in role_actions)


def test_everyday_role_does_not_need_mfa(template: dict[str, Any]) -> None:
    [trust] = template["Resources"]["UserRole"]["Properties"]["AssumeRolePolicyDocument"][
        "Statement"
    ]
    assert "Condition" not in trust


def test_everyday_user(template: dict[str, Any]) -> None:
    [user] = resources(template, "AWS::IAM::User").values()
    props = user["Properties"]
    assert props["UserName"] == {"Ref": "UserName"}
    assert props["LoginProfile"] == {
        "Password": {"Ref": "ConsolePassword"},
        "PasswordResetRequired": True,
    }
    attached = [p["Ref"] for p in props["ManagedPolicyArns"] if "Ref" in p]
    assert set(attached) == set(resources(template, "AWS::IAM::ManagedPolicy"))
    rules = [*statements(user)]
    for name in attached:
        rules += template["Resources"][name]["Properties"]["PolicyDocument"]["Statement"]
    allowed = {a for s in rules for a in as_list(s["Action"]) if s["Effect"] == "Allow"}
    assert allowed == {
        # Look at the bucket: names only, no file.
        "s3:ListAllMyBuckets",
        "s3:ListBucket",
        "s3:GetBucketLocation",
        # Its own choice of how long it can delete (test_delete_sign_in.py).
        "iam:ListUserTags",
        "iam:TagUser",
        "sts:AssumeRole",
        "iam:ChangePassword",
        "iam:GetUser",
        "iam:GetLoginProfile",
        "iam:GetAccountPasswordPolicy",
        "iam:CreateVirtualMFADevice",
        "iam:DeleteVirtualMFADevice",
        "iam:EnableMFADevice",
        "iam:DeactivateMFADevice",
        "iam:ListMFADevices",
        "iam:ResyncMFADevice",
        "iam:ListVirtualMFADevices",
    }
    [assume] = [s for s in statements(user) if s["Action"] == "sts:AssumeRole"]
    assert resource_text(assume["Resource"]).count("role/IceDepot") == 2
    # `aws login` rights come from AWS's own managed policy, not from a guessed ARN.
    assert ':iam::aws:policy/SignInLocalDevelopmentAccess"' in resource_text(
        props["ManagedPolicyArns"]
    )
    [mfa] = [
        s
        for s in statements(user)
        if s["Effect"] == "Allow" and "iam:CreateVirtualMFADevice" in as_list(s["Action"])
    ]
    assert resource_text(mfa["Resource"]).endswith(':mfa/*"}')  # any device name


MFA_CHANGES = {
    "iam:CreateVirtualMFADevice",
    "iam:DeleteVirtualMFADevice",
    "iam:EnableMFADevice",
    "iam:DeactivateMFADevice",
    "iam:ResyncMFADevice",
}
RECENT_MFA = {
    "Bool": {"aws:MultiFactorAuthPresent": "true"},
    "NumericLessThan": {"aws:MultiFactorAuthAge": "900"},
}


def _user_statements(template: dict[str, Any]) -> list[dict[str, Any]]:
    [user] = resources(template, "AWS::IAM::User").values()
    return list(statements(user))


def test_mfa_changes_need_a_recent_mfa_sign_in(template: dict[str, Any]) -> None:
    # A copied `aws login` sign-in must not add its own MFA device and then reach IceDepotAdmin.
    allows = [
        s
        for s in _user_statements(template)
        if s["Effect"] == "Allow" and MFA_CHANGES & set(as_list(s["Action"]))
    ]
    assert {a for s in allows for a in as_list(s["Action"])} == MFA_CHANGES
    for statement in allows:
        assert statement["Condition"] == RECENT_MFA, statement["Sid"]


def test_mfa_changes_are_denied_without_a_recent_mfa_sign_in(template: dict[str, Any]) -> None:
    denies = {s["Sid"]: s for s in _user_statements(template) if s["Effect"] == "Deny"}
    assert set(denies) == {"NoMfaChangesWithoutMfa", "NoMfaChangesWithOldMfa"}
    for statement in denies.values():
        assert set(as_list(statement["Action"])) == MFA_CHANGES
        assert statement["Resource"] == "*"
    # IfExists: a session without the key (no MFA at all) is denied too.
    assert denies["NoMfaChangesWithoutMfa"]["Condition"] == {
        "BoolIfExists": {"aws:MultiFactorAuthPresent": "false"}
    }
    assert denies["NoMfaChangesWithOldMfa"]["Condition"] == {
        "NumericGreaterThanEqualsIfExists": {"aws:MultiFactorAuthAge": "900"}
    }


def test_listing_mfa_devices_needs_no_mfa(template: dict[str, Any]) -> None:
    listing = {
        a: s
        for s in _user_statements(template)
        if s["Effect"] == "Allow"
        for a in as_list(s["Action"])
        if a in {"iam:ListMFADevices", "iam:ListVirtualMFADevices"}
    }
    assert set(listing) == {"iam:ListMFADevices", "iam:ListVirtualMFADevices"}
    for statement in listing.values():
        assert "Condition" not in statement
        assert not MFA_CHANGES & set(as_list(statement["Action"]))
    assert resource_text(listing["iam:ListMFADevices"]["Resource"]).endswith(
        ':user/${!aws:username}"}'
    )


def test_mfa_change_age_matches_the_setup_steps(template: dict[str, Any]) -> None:
    assert int(RECENT_MFA["NumericLessThan"]["aws:MultiFactorAuthAge"]) == (
        setup_guide.MFA_CHANGE_MAX_AGE_MINUTES * 60
    )


def test_every_s3_allow_is_limited_to_this_account(template: dict[str, Any]) -> None:
    checked = 0
    holders = [statements(role) for role in resources(template, "AWS::IAM::Role").values()]
    holders += [
        iter(policy["Properties"]["PolicyDocument"]["Statement"])
        for policy in resources(template, "AWS::IAM::ManagedPolicy").values()
    ]
    for holder in holders:
        for statement in holder:
            actions = as_list(statement["Action"])
            if statement["Effect"] != "Allow" or not any(a.startswith("s3:") for a in actions):
                continue
            if statement.get("Sid") == "ListBucketNames":
                continue  # the one exception: AWS accepts only "*" for s3:ListAllMyBuckets
            condition = statement.get("Condition", {}).get("StringEquals", {})
            assert condition.get("aws:ResourceAccount") == {"Ref": "AWS::AccountId"}, statement
            checked += 1
    assert checked >= 9


def test_no_access_keys(template: dict[str, Any]) -> None:
    assert resources(template, "AWS::IAM::AccessKey") == {}


def test_password_parameter(template: dict[str, Any]) -> None:
    password = template["Parameters"]["ConsolePassword"]
    assert password["NoEcho"] is True
    assert password["MinLength"] == 14
    assert "Default" not in password
    assert template["Parameters"]["UserName"]["Default"] == "icedepot"


def test_password_never_in_outputs(template: dict[str, Any]) -> None:
    assert "ConsolePassword" not in json.dumps(template["Outputs"])


def test_budget(template: dict[str, Any]) -> None:
    assert template["Parameters"]["BudgetAmount"]["Default"] == 5
    [budget] = resources(template, "AWS::Budgets::Budget").values()
    props = budget["Properties"]
    assert props["Budget"]["TimeUnit"] == "MONTHLY"
    assert props["Budget"]["BudgetLimit"] == {"Amount": {"Ref": "BudgetAmount"}, "Unit": "USD"}
    subscribers = [s for n in props["NotificationsWithSubscribers"] for s in n["Subscribers"]]
    assert subscribers and all(s["Address"] == {"Ref": "OwnerEmail"} for s in subscribers)


def test_role_session_lengths(template: dict[str, Any]) -> None:
    """IceDepotUser allows 12-hour sessions, for share links; admin stays at 1 hour."""
    roles = template["Resources"]
    assert roles["UserRole"]["Properties"]["MaxSessionDuration"] == 12 * 3600
    assert roles["AdminRole"]["Properties"]["MaxSessionDuration"] == 3600
