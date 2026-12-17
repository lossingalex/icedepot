# SPDX-License-Identifier: Apache-2.0
"""The AWS setup steps, shown on the setup page and by `icedepot setup aws`.

The person deploys the setup stack on AWS's own pages. IceDepot never deploys it and never asks
for the console password (safety rule 4).
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib.resources import files

TEMPLATE_NAME = "icedepot-setup.yaml"
STACK_NAME = "icedepot"
AWS_CONSOLE = "https://console.aws.amazon.com/"
AWS_CLI_MIN_VERSION = "2.32"
SIGN_IN_DAYS = 90
ADMIN_MFA_MAX_AGE_HOURS = 12  # the IceDepotAdmin trust policy's aws:MultiFactorAuthAge limit


def template_bytes() -> bytes:
    return (files("icedepot") / "aws" / TEMPLATE_NAME).read_bytes()


@dataclass(frozen=True)
class Step:
    title: str
    detail: str


def steps() -> list[Step]:
    return [
        Step(
            "Save the setup template",
            f"Save {TEMPLATE_NAME} on your computer. It describes everything IceDepot needs in "
            "your AWS account.",
        ),
        Step(
            "Sign in to AWS as the root user, once",
            f"Open {AWS_CONSOLE} and sign in with your AWS account email (the root user). "
            "This is the only time IceDepot setup needs the root user.",
        ),
        Step(
            "Choose your archive's region",
            "In the region menu at the top right, choose where your archive will live. "
            "US East (N. Virginia), us-east-1, has the lowest Deep Archive price.",
        ),
        Step(
            "Create the stack from the template",
            'Open CloudFormation, choose "Create stack", then "With new resources (standard)". '
            'Choose "Upload a template file", then "Choose file" and pick '
            f'{TEMPLATE_NAME}. Choose "Next".',
        ),
        Step(
            "Fill in the form",
            f"Stack name: {STACK_NAME}. Enter your email address and the monthly cost alert. "
            'Keep the user name "icedepot" or choose another, and type a first password of at '
            'least 14 characters. Choose "Next", then "Next" again.',
        ),
        Step(
            "Allow the sign-in user and submit",
            'On the review page, tick "I acknowledge that AWS CloudFormation might create IAM '
            'resources with custom names", then choose "Submit". The stack creates one user '
            'and two roles for IceDepot. After a few minutes the status shows "CREATE_COMPLETE".',
        ),
        Step(
            "Confirm the email from AWS",
            'Open the email "AWS Notification - Subscription Confirmation" and choose '
            '"Confirm subscription", so you get an email when restored files are ready.',
        ),
        Step(
            f"Let your IceDepot sign-in last {SIGN_IN_DAYS} days",
            'Still as root, open IAM, choose "Users", then your IceDepot user. In the '
            '"Summary" section, choose "Edit". For "Sign-in duration", choose '
            f'{SIGN_IN_DAYS} days (or "Custom duration" and {SIGN_IN_DAYS} days), then choose '
            f'"Save changes". "aws login" then keeps you signed in for up to {SIGN_IN_DAYS} '
            "days. Console sign-ins are not affected, and the new duration counts only for "
            "sign-ins made after the change. The sign-in is a file on your computer: a copy "
            "on another computer may give the same access until it ends, so on a shared "
            "computer choose a shorter duration. You can skip this step; sign-ins then last "
            "12 hours. Deleting and bucket settings still need a sign-in with MFA in the "
            "last 12 hours.",
        ),
        Step(
            "Sign out of root and sign in as your IceDepot user",
            'In the stack\'s "Outputs" tab, open the SignInPage address. Sign in with your '
            "IceDepot user name and first password. AWS asks you to choose a new password.",
        ),
        Step(
            "Turn on MFA",
            'Choose your user name at the top right, then "Security credentials", then '
            '"Assign MFA device", and follow the steps with an authenticator app. '
            "MFA is needed to delete from the archive and to change bucket settings. "
            'Everyday work does not need it. If you turn it on later, run "aws login" again. '
            "Deleting and bucket settings need a sign-in with MFA in the last 12 hours, "
            'so run "aws login" again before using them.',
        ),
        Step(
            "Sign in for IceDepot",
            f"Install the AWS CLI, version {AWS_CLI_MIN_VERSION} or newer, from AWS's website. "
            'Then run "aws login" in a terminal and sign in as your IceDepot user in the '
            "browser page that opens. If it asks for a region, give the one you chose above.",
        ),
        Step(
            "Open IceDepot again",
            "Reload the IceDepot home page. It shows who is signed in and checks your bucket. "
            'If your archive is not in the region "aws login" uses, run '
            '"icedepot setup aws --region <your region>" once.',
        ),
    ]


def sign_in_steps() -> list[Step]:
    """The last two steps: sign in with `aws login`, then open IceDepot again."""
    return steps()[-2:]
