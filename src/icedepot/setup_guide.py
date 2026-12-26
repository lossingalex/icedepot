# SPDX-License-Identifier: Apache-2.0
"""The AWS setup steps, shown on the setup page and by `icedepot setup aws`.

The person deploys the setup stack on AWS's own pages. IceDepot never deploys it and never asks
for the console password (safety rule 4).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from importlib.resources import files

from icedepot.core import auth
from icedepot.core.readme import PROJECT_URL

TEMPLATE_NAME = "icedepot-setup.yaml"
STACK_NAME = "icedepot"
_LOOK_AFTER = f"{PROJECT_URL}/blob/main/docs/guide/look-after.md"
UPDATE_SETUP = f"{_LOOK_AFTER}#update-your-aws-setup"
USER_NAME_CHANGED = f"{_LOOK_AFTER}#if-you-cannot-sign-in-after-the-update"
AWS_CONSOLE = "https://console.aws.amazon.com/"
AWS_CLI_MIN_VERSION = "2.32"
SIGN_IN_DAYS = 90  # the template's SignInDays default
ADMIN_MFA_MAX_AGE_HOURS = 24  # how old an MFA sign-in may be for IceDepotAdmin, unless chosen
MFA_CHANGE_MAX_AGE_MINUTES = 15  # the everyday user's limit for changing its MFA devices


# AWS's free plan and its two ways to sign up, checked 2026-12-23 on the pages below and on
# https://aws.amazon.com/free/terms/. In an account of the newer sign-up AWS denies
# `iam:*LoginProfile*`, so the setup stack cannot create the everyday user:
# https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html
# IceDepot's roles cannot read the plan of an account, so this is said to everyone.
AWS_PLANS = "https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html"
FREE_PLAN_TITLE = "Do not archive in an account on AWS's free plan"
FREE_PLAN = (
    "AWS closes such an account after 6 months, or sooner when its credits are used up, and "
    "deletes everything in it 90 days later, your archive too. IceDepot cannot see which plan "
    "you have. To check, sign in to AWS with your account email (the root user, not your "
    "IceDepot user): the first page shows the days left of a free plan. If you see them, upgrade "
    "to the paid plan before you archive anything: you then pay only for what you use. Accounts "
    "created before 15 July 2025 have no free plan."
)
AWS_SIGN_UP = "https://docs.aws.amazon.com/accounts/latest/reference/getting-started.html"
NEW_ACCOUNT_TITLE = "No AWS account yet?"
NEW_ACCOUNT = (
    'Create it with the sign-up that AWS calls "Sign up for AWS (advanced)", and choose the paid '
    "plan. The setup does not work in an account made with AWS's newer, shorter sign-up."
)


# The label of the template's UserName field on AWS's form. The page has a name and a password box,
# so a browser or password manager may take it for a sign-in form and fill it in. A changed name
# replaces the IAM user: a new one is made, and the old one is deleted, or left without rights when
# AWS cannot delete it (it has an MFA device).
USER_NAME_LABEL = "User name to sign in with"
KEEP_USER_NAME = (
    f'Look at "{USER_NAME_LABEL}" (UserName) before you go on: it must still be the name you sign '
    "in to IceDepot with. A browser or a password manager can put another one there by itself, "
    "for example your email. With another name, AWS makes a new user and yours stops working."
)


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
            "Before you go on, look at the user name and the password again: a browser or a "
            "password manager can fill them in by itself, for example with your email. "
            'Choose "Next".',
        ),
        Step(
            "Allow the sign-in user and submit",
            'On the next page, "Configure stack options", change nothing, but tick "I acknowledge '
            'that AWS CloudFormation might create IAM resources with custom names" and choose '
            '"Next". On the last page, choose "Submit". The stack creates one user '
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
            "Deleting and bucket settings need a sign-in with MFA in the last 24 hours, "
            'so run "aws login" again before using them. '
            "You can choose a longer time in IceDepot's Settings.",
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
            'Then press "Sign in to AWS" in IceDepot, or run "aws login" in a terminal, and sign '
            "in as your IceDepot user in the browser page that opens. When asked for a region, "
            "give the one you chose above.",
        ),
        Step(
            "Open IceDepot again",
            "Reload the IceDepot overview. It shows who is signed in and checks your bucket. "
            'If your archive is not in the region "aws login" uses, run '
            '"icedepot setup aws --region <your region>" once.',
        ),
    ]


def sign_in_steps() -> list[Step]:
    """The last two steps: sign in with `aws login`, then open IceDepot again."""
    return steps()[-2:]


def update_steps() -> list[str]:
    """How to bring an existing stack up to date with the template of this IceDepot. Every
    answer, the password and the files stay as they are."""
    return [
        "Sign in to the AWS console with your account email (the root user), choose the region of "
        "your archive, and open CloudFormation.",
        f'Choose the stack named {STACK_NAME}, then "Update", "Make a direct update", "Replace '
        f'existing template", "Upload a template file", and choose {TEMPLATE_NAME}.',
        'Keep every answer as it is. For the password, choose "Use existing value". If your setup '
        "is older than 17 December 2026, SignInDays is a new question: 90 keeps you signed in for "
        "90 days, 0 for 12 hours as before.",
        KEEP_USER_NAME,
        "Tick the box that says AWS may create IAM resources. On the last page, UserName must say "
        '"Use existing value", or your user name: nothing can fill it in there. Then submit, and '
        'wait for "UPDATE_COMPLETE".',
        "Sign out of the AWS console. Otherwise AWS offers that sign-in to IceDepot, which "
        "refuses it.",
        "Sign in to IceDepot again, with your IceDepot user and your MFA code, then come back "
        "here.",
    ]


@dataclass(frozen=True)
class CliStep:
    """A step to install the AWS CLI, with a link or a command to copy."""

    title: str
    detail: str
    link: str = ""
    link_text: str = ""
    command: str = ""


CLI_HOST = "https://awscli.amazonaws.com/"
CLI_GUIDE = "https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html"


def cli_steps(system: str) -> list[CliStep]:
    """How to install or update the AWS CLI on ``system`` (as ``sys.platform`` names it), as
    AWS documents it. The same steps do both."""
    last = CliStep(
        "Come back to this page",
        'Press "Check again". If IceDepot still does not find it, stop IceDepot and start it '
        "again.",
    )
    if system == "darwin":
        return [
            CliStep(
                "Download AWS's installer",
                "If you installed the AWS CLI with Homebrew, run brew upgrade awscli in a "
                "terminal instead, and go to the last step.",
                f"{CLI_HOST}AWSCLIV2.pkg",
                "Download AWSCLIV2.pkg from AWS",
            ),
            CliStep("Open the downloaded file", "Follow its steps and keep what it proposes."),
            last,
        ]
    if system == "win32":
        return [
            CliStep(
                "Download AWS's installer",
                "It works for all users of this PC, and Windows asks for an administrator.",
                f"{CLI_HOST}AWSCLIV2.msi",
                "Download AWSCLIV2.msi from AWS",
            ),
            CliStep("Open the downloaded file", "Follow its steps and keep what it proposes."),
            last,
        ]
    return [
        CliStep(
            "Install it with AWS's own installer",
            "Run this in a terminal. If you installed the AWS CLI with your system's packages "
            "or with snap, update it the same way instead.",
            command=f"curl -fsSL {CLI_HOST}v2/install.sh | bash",
        ),
        CliStep(
            "Or follow AWS's guide",
            "It has the steps for each kind of Linux.",
            CLI_GUIDE,
            "Open AWS's guide",
        ),
        last,
    ]


STACK = "stack"
EMAIL = "email"
MFA = "mfa"
SIGN_IN = "sign-in"


@dataclass(frozen=True)
class Phase:
    """One part of the setup, with its steps. ``first`` is the number of its first step.

    ``found`` says IceDepot checked it, ``ticked`` that the person marked it as done, and
    ``missing`` that IceDepot looked and did not find it.
    """

    key: str
    title: str
    first: int
    steps: tuple[Step, ...]
    found: bool = False
    ticked: bool = False
    missing: bool = False
    current: bool = False

    @property
    def done(self) -> bool:
        return self.found or self.ticked

    @property
    def can_tick(self) -> bool:
        """Whether the person says if it is done, because IceDepot cannot see it."""
        return self.key != SIGN_IN and not self.found and not self.missing


# The last step of each part of `steps()`.
_PHASES = (
    (STACK, "Create the stack in AWS", 6),
    (EMAIL, "Confirm the email from AWS", 7),
    (MFA, "Turn on MFA for your IceDepot user", 8),
    (SIGN_IN, "Sign in on this computer", 11),
)
PHASE_KEYS = tuple(key for key, _, _ in _PHASES)


def phases(state: auth.SignIn, mfa: bool | None = None, ticked: Iterable[str] = ()) -> list[Phase]:
    """The setup as four phases, each found, marked as done by the person, or still to do.

    What IceDepot found or did not find wins over what the person marked: a stack that is
    not in the account is not done. The first phase that is not done is the current one.
    """
    signed_in = state in {auth.SignIn.READY, auth.SignIn.SETUP_MISSING}
    found = {STACK: state is auth.SignIn.READY, SIGN_IN: signed_in, MFA: mfa is True}
    missing = {STACK: state is auth.SignIn.SETUP_MISSING, MFA: mfa is False}
    marked = set(ticked)
    every = steps()
    result: list[Phase] = []
    start = 0
    current = False
    for key, title, end in _PHASES:
        phase = Phase(
            key,
            title,
            start + 1,
            tuple(every[start:end]),
            found=found.get(key, False),
            missing=missing.get(key, False),
        )
        phase = replace(phase, ticked=phase.can_tick and key in marked)
        if not phase.done and not current:
            phase = replace(phase, current=True)
            current = True
        result.append(phase)
        start = end
    return result
