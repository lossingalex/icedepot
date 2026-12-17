# SPDX-License-Identifier: Apache-2.0
"""Deploy the template in moto's CloudFormation (never in a real account).

moto does not model everything: it skips AWS::SNS::Subscription, AWS::Budgets::Budget and
AWS::S3::BucketPolicy (test_no_overwrite_policy.py evaluates that policy),
and does not apply every bucket property or the user's login profile. It runs a custom
resource's function only with Docker, so the stack is deployed with SignInDays 0 (no sign-in
duration function); test_sign_in_function.py runs that function on its own. test_template.py
covers those parts, and the maintainer's manual check on a real account is the final proof.
"""

from importlib.resources import files
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

TEMPLATE = Path(str(files("icedepot") / "aws" / "icedepot-setup.yaml"))


@pytest.mark.filterwarnings("ignore:Tried to parse:UserWarning")
def test_stack_deploys_with_expected_outputs() -> None:
    with mock_aws():
        cloudformation = boto3.client("cloudformation", region_name="eu-west-3")
        cloudformation.create_stack(
            StackName="icedepot",
            TemplateBody=TEMPLATE.read_text(),
            Capabilities=["CAPABILITY_NAMED_IAM"],
            Parameters=[
                {"ParameterKey": "OwnerEmail", "ParameterValue": "owner@example.com"},
                {"ParameterKey": "ConsolePassword", "ParameterValue": "a-long-test-password-1"},
                {"ParameterKey": "SignInDays", "ParameterValue": "0"},
            ],
        )
        [stack] = cloudformation.describe_stacks(StackName="icedepot")["Stacks"]
        assert stack["StackStatus"] == "CREATE_COMPLETE"
        outputs = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
        assert outputs == {
            "BucketName": "icedepot-123456789012-eu-west-3",
            "SignInUser": "icedepot",
            "SignInPage": "https://123456789012.signin.aws.amazon.com/console",
            "UserRoleArn": "arn:aws:iam::123456789012:role/IceDepotUser",
            "AdminRoleArn": "arn:aws:iam::123456789012:role/IceDepotAdmin",
        }
        # Real CloudFormation masks NoEcho parameters; moto does not, so check the outputs only.
        assert "a-long-test-password-1" not in str(stack["Outputs"])

        iam = boto3.client("iam", region_name="eu-west-3")
        # SignInDays 0: no sign-in duration function, role or output.
        names = {
            r["LogicalResourceId"]
            for r in cloudformation.list_stack_resources(StackName="icedepot")[
                "StackResourceSummaries"
            ]
        }
        assert not names & {
            "SignInDuration",
            "SignInDurationFunction",
            "SignInDurationFunctionRole",
        }
        # moto does not create the login profile; test_template.py checks PasswordResetRequired.
        assert iam.get_user(UserName="icedepot")["User"]["UserName"] == "icedepot"
        assert iam.list_access_keys(UserName="icedepot")["AccessKeyMetadata"] == []
        s3 = boto3.client("s3", region_name="eu-west-3")
        s3.head_bucket(
            Bucket=outputs["BucketName"]
        )  # exists; settings are checked in test_template.py
