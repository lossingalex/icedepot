# SPDX-License-Identifier: Apache-2.0
"""How old the MFA sign-in may be for a delete (specs/delete-sign-in).

The choice is the tag ``icedepot-delete-sign-in`` on the person's own IAM user, which the trust
policy of ``IceDepotAdmin`` in the setup stack reads: AWS itself refuses an older sign-in, also
outside IceDepot. It is kept in AWS only, so it counts for every computer. AWS lets the user
change it only in a sign-in with MFA from the last 15 minutes.

Only the sign-in session is used here, for reads and for this one tag of the user itself.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError

from icedepot.core import sign_in

TAG = "icedepot-delete-sign-in"
SESSION = "session"  # as long as the sign-in lasts
DAYS = (1, 3, 7, 14, 30)
CHOICES = (*(str(days) for days in DAYS), SESSION)  # the values the setup template knows
DEFAULT = "1"  # what AWS applies without a tag
OLD_SETUP_HOURS = 12  # the fixed limit of a setup made before there was a choice
CHANGE_MINUTES = 15  # how recent the MFA sign-in must be to change it

# No answer, or one that is not from AWS, such as the page of a hotel network.
_NO_ANSWER = (BotoCoreError, ResponseParserError)
_REFUSED = {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation"}


class State(enum.Enum):
    KNOWN = "known"
    OLD_SETUP = "old-setup"  # AWS does not let the user read its choice: there is none yet
    UNKNOWN = "unknown"  # not an IAM user, or AWS did not answer


@dataclass(frozen=True)
class Limit:
    """What AWS asks of a sign-in for a delete, as far as IceDepot could read it."""

    state: State
    choice: str = DEFAULT


UNKNOWN = Limit(State.UNKNOWN)
OLD_SETUP = Limit(State.OLD_SETUP)


class LimitError(Exception):
    """The choice was not changed. The text says why."""


class NotAChoice(LimitError):
    """AWS knows no such choice."""


class NeedsUpdate(LimitError):
    """The setup in the AWS account is older than the choice."""


class NeedsNewSignIn(LimitError):
    """The sign-in was made without MFA, or more than ``CHANGE_MINUTES`` minutes ago."""


NOT_A_CHOICE = f"Choose one of: {', '.join(CHOICES)}."
NEEDS_UPDATE = (
    "Your AWS setup is older than this choice, so nothing was changed. Update it first: the "
    f"steps are in Settings. Until then, deleting needs a sign-in with MFA in the last "
    f"{OLD_SETUP_HOURS} hours."
)
NEEDS_NEW_SIGN_IN = (
    f"Nothing was changed yet: AWS asks for a sign-in with your MFA code from the last "
    f"{CHANGE_MINUTES} minutes. Sign in again, then save within {CHANGE_MINUTES} minutes. If "
    "AWS's page offers a sign-in that is already open, sign out there first, so that it asks "
    "for your code."
)
NO_ANSWER = "AWS did not answer as expected, so the choice may not be changed. Try again."
NOT_A_USER = "Sign in as your IceDepot user to change this. Nothing was changed."


def label(choice: str) -> str:
    """The choice in words."""
    if choice == SESSION:
        return "as long as you are signed in"
    return "1 day (24 hours)" if choice == "1" else f"{choice} days"


def needs(limit: Limit) -> str:
    """The sign-in that a delete needs, in words that follow "needs"."""
    if limit.state is State.OLD_SETUP:
        return f"a sign-in with MFA in the last {OLD_SETUP_HOURS} hours"
    if limit.state is State.UNKNOWN:
        return "a recent sign-in with MFA"
    if limit.choice == SESSION:
        return "a sign-in made with MFA"
    if limit.choice == "1":
        return "a sign-in with MFA in the last 24 hours"
    return f"a sign-in with MFA in the last {limit.choice} days"


_REFUSAL = "Deleting from the archive works through the IceDepotAdmin role, which needs "


def is_refusal(text: str) -> bool:
    """Whether a text is one of ``refusal``: signing in again helps."""
    return text.startswith(_REFUSAL)


def refusal(limit: Limit) -> str:
    """Why AWS refused a delete, and what to do. Fixed words only."""
    text = (
        f"{_REFUSAL}{needs(limit)}. Sign in again with `aws login` and your MFA code, then "
        "try again."
    )
    if limit.state is State.OLD_SETUP:
        text += " To choose a longer time, update your AWS setup: Settings says how."
    return text


def ends_sooner(choice: str, duration: sign_in.Duration | None) -> bool:
    """Whether the sign-in itself is over before the chosen time is."""
    if duration is None or choice == SESSION:
        return False
    return duration.effective_seconds < int(choice) * sign_in.DAY


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def read(iam: Any, arn: str) -> Limit:
    """The choice of the signed-in IAM user. Never fails. ``iam`` has the sign-in session."""
    user = sign_in.iam_user_name(arn)
    if user is None:
        return UNKNOWN
    try:
        tags = iam.list_user_tags(UserName=user, MaxItems=100)["Tags"]
    except ClientError as error:
        return OLD_SETUP if _code(error) in _REFUSED else UNKNOWN
    except _NO_ANSWER:
        return UNKNOWN
    # Like AWS, whatever the capital letters in the name of a tag made by hand.
    value = next((tag["Value"] for tag in tags if tag["Key"].lower() == TAG), DEFAULT)
    # AWS gives the shortest time for a value it does not know.
    return Limit(State.KNOWN, value if value in CHOICES else DEFAULT)


def choose(iam: Any, arn: str, choice: str) -> Limit:
    """Keep the choice in AWS. Raises LimitError when it was not changed."""
    if choice not in CHOICES:
        raise NotAChoice(NOT_A_CHOICE)
    user = sign_in.iam_user_name(arn)
    if user is None:
        raise LimitError(NOT_A_USER)
    # Asked first: AWS refuses in the same words when the setup is old and when the sign-in is.
    if read(iam, arn).state is State.OLD_SETUP:
        raise NeedsUpdate(NEEDS_UPDATE)
    try:
        iam.tag_user(UserName=user, Tags=[{"Key": TAG, "Value": choice}])
    except ClientError as error:
        if _code(error) in _REFUSED:
            raise NeedsNewSignIn(NEEDS_NEW_SIGN_IN) from None
        raise LimitError(NO_ANSWER) from error
    except _NO_ANSWER as error:
        raise LimitError(NO_ANSWER) from error
    return Limit(State.KNOWN, choice)
