# SPDX-License-Identifier: Apache-2.0
"""The IceDepot user's sign-in: how long an `aws login` lasts, and whether MFA is on.

The setup stack sets it (`SignInDays`, 90 by default). IceDepot only reads it, with the sign-in
session's own `iam:GetLoginProfile` on itself, and never changes it. The answer holds no password.
MFA is read the same way, with `iam:ListMFADevices` on the user itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

HOUR = 3600
DAY = 24 * HOUR
AWS_DEFAULT_SECONDS = 12 * HOUR
SHORT_BELOW_SECONDS = 7 * DAY  # shorter than this, the person signs in more than once a week
RECOMMENDED_DAYS = 90
ADVICE = (
    f"To sign in less often, choose SignInDays {RECOMMENDED_DAYS} when you update your icedepot "
    "stack in CloudFormation with the latest template, or change the sign-in duration in the IAM "
    'console (see docs/aws-access.md, How long a sign-in lasts). Then run "aws login" again.'
)


@dataclass(frozen=True)
class Duration:
    """The user's sign-in duration. `seconds` is None when none is set (AWS's default applies)."""

    seconds: int | None

    @property
    def effective_seconds(self) -> int:
        return AWS_DEFAULT_SECONDS if self.seconds is None else self.seconds

    @property
    def label(self) -> str:
        if self.seconds is None:
            return "12 hours (AWS's default)"
        return describe(self.seconds)

    @property
    def short(self) -> bool:
        return self.effective_seconds < SHORT_BELOW_SECONDS

    @property
    def sentence(self) -> str:
        return f'Your "aws login" sign-in lasts up to {self.label}.'

    @property
    def advice(self) -> str:
        return ADVICE if self.short else ""


def describe(seconds: int) -> str:
    if seconds >= DAY and seconds % DAY == 0:
        days = seconds // DAY
        return f"{days} day" if days == 1 else f"{days} days"
    hours = max(1, round(seconds / HOUR))
    return f"{hours} hour" if hours == 1 else f"{hours} hours"


def iam_user_name(arn: str) -> str | None:
    """The user name in an IAM user's ARN (`...:user/<path>/<name>`), or None for anything else."""
    prefix, _, resource = arn.partition(":user/")
    if not resource or not prefix.startswith("arn:") or ":iam::" not in prefix:
        return None
    return resource.rsplit("/", 1)[-1] or None


def read_duration(iam: Any, arn: str) -> Duration | None:
    """The signed-in IAM user's sign-in duration, or None when it cannot be read.

    `iam` is a client with the sign-in session (not a role): the everyday user may call
    GetLoginProfile on itself only. Any error gives None, so the caller shows nothing.
    """
    user = iam_user_name(arn)
    if user is None:
        return None
    try:
        profile = iam.get_login_profile(UserName=user)["LoginProfile"]
    except (ClientError, BotoCoreError):
        return None
    value = profile.get("MaxSigninSessionDuration")
    return Duration(int(value) if value else None)


def read_mfa(iam: Any, arn: str) -> bool | None:
    """Whether the signed-in IAM user has an MFA device, or None when it cannot be read.

    `iam` is a client with the sign-in session: the everyday user may list its own devices.
    """
    user = iam_user_name(arn)
    if user is None:
        return None
    try:
        return bool(iam.list_mfa_devices(UserName=user)["MFADevices"])
    except (ClientError, BotoCoreError):
        return None
