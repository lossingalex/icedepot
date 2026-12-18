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
SIGN_IN_DAYS = 90  # the template's SignInDays default
ADMIN_MFA_MAX_AGE_HOURS = 12  # the IceDepotAdmin trust policy's aws:MultiFactorAuthAge limit
MFA_CHANGE_MAX_AGE_MINUTES = 15  # the everyday user's limit for changing its MFA devices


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
            f'least 14 characters. Keep SignInDays at {SIGN_IN_DAYS}: "aws login" then keeps '
            f"you signed in for up to {SIGN_IN_DAYS} days, so you sign in a few times a year. "
            "Console sign-ins are not affected, and the duration counts only for sign-ins made "
            "after it is set. The sign-in is a file on your computer: a copy on another computer "
            "may give the same access until it ends, so on a shared computer choose fewer days. "
            "0 keeps AWS's default of 12 hours. "
            'Choose "Next", then "Next" again.',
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
            "Turn on MFA for your IceDepot user",
            'Still signed in as the root user, open IAM, choose "Users", then your IceDepot '
            'user, then the "Security credentials" tab. Choose "Assign MFA device" and follow '
            "the steps with an authenticator app on your phone. Root adds the first device "
            "because your IceDepot user can change its own MFA devices only within "
            "15 minutes of a sign-in with MFA, so a stolen sign-in cannot add a device of its "
            "own. "
            "MFA is needed to delete from the archive and to change bucket settings. "
            "Everyday work does not need it. If you turn it on later, sign in as root and "
            'assign it the same way, then run "aws login" again. '
            "Deleting and bucket settings need a sign-in with MFA in the last 12 hours, "
            'so run "aws login" again before using them.',
        ),
        Step(
            "Sign out of root and sign in as your IceDepot user",
            'In the stack\'s "Outputs" tab, open the SignInPage address. Sign in with your '
            "IceDepot user name and first password. AWS asks for the code from your "
            "authenticator app and for a new password.",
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
