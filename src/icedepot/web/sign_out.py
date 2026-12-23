# SPDX-License-Identifier: Apache-2.0
"""The sign-out page (specs/aws-sign-in): ``/sign-out`` stops the work that needs AWS, then runs
the AWS CLI's ``aws logout`` in the background, and shows how far it is.

It removes the sign-in from this computer only. AWS is not told, and the page says so.
"""

from __future__ import annotations

import enum
import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from icedepot import setup_guide
from icedepot.core import auth, aws_login, marker, sign_in
from icedepot.core.aws_login import Problem
from icedepot.web.archive import REFUSED, form_fields
from icedepot.web.look import Look
from icedepot.web.runner import ArchiveRunner
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings
from icedepot.web.sign_in import FindCli, SignInDesk

log = logging.getLogger(__name__)

# How long the current file of an upload may take to end, as when the system stops IceDepot.
WAIT_SECONDS = 60.0
CUT_SECONDS = 15.0  # then for the work that lost its keys to end
STEP_SECONDS = 0.5
LOOK_SECONDS = 0.1  # between two looks at work outside the runner
CLOSE_SECONDS = 2 * aws_login.LOGOUT_SECONDS

HELD = "You signed out of AWS, so the uploads wait for you."


class Step(enum.Enum):
    STOPPING = "stopping"  # looking for the AWS CLI, then waiting for the work to stop
    REMOVING = "removing"  # the AWS CLI removes the sign-in
    OVER = "over"


@dataclass(frozen=True)
class Attempt:
    """One press of the button, as the page shows it."""

    number: int
    profile: aws_login.Profile
    step: Step = Step.STOPPING
    cli: aws_login.Cli | None = None
    problem: Problem | None = None

    @property
    def over(self) -> bool:
        return self.step is Step.OVER


def start_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="icedepot-sign-out", daemon=True).start()


class SignOutDesk:
    """The one sign-out of the server. It holds the sign-in desk while it works."""

    def __init__(
        self,
        sign_in_desk: SignInDesk,
        runner: ArchiveRunner,
        then: Callable[[], None],
        *,
        stop_delete: Callable[[], None] = lambda: None,
        find_cli: FindCli = aws_login.installed,
        start: Callable[[Callable[[], None]], None] = start_thread,
        clock: Callable[[], float] = time.monotonic,
        wait_seconds: float = WAIT_SECONDS,
    ) -> None:
        """``then`` is called once nobody is signed in any more. ``stop_delete`` asks the delete
        of a folder to stop after the files under way."""
        self._sign_in = sign_in_desk
        self._runner = runner
        self._then = then
        self._stop_delete = stop_delete
        self._find_cli = find_cli
        self._start = start
        self._clock = clock
        self._wait_seconds = wait_seconds
        self._guard = threading.Lock()
        self._ended = threading.Event()
        self._ended.set()
        self._closing = threading.Event()
        self._attempt: Attempt | None = None

    def view(self) -> Attempt | None:
        with self._guard:
            return self._attempt

    def begin(self) -> Attempt | None:
        """Start signing out, unless that is under way. None when there is nothing to sign out
        of, or while a sign-in is under way."""
        profile = aws_login.read_profile()
        with self._guard:
            last = self._attempt
            if last is not None and not last.over:
                return last
            if profile.other_kind or not aws_login.signed_in_here(profile):
                return None
            if self._closing.is_set() or not self._sign_in.hold():
                return None
            attempt = Attempt(last.number + 1 if last is not None else 1, profile)
            self._attempt = attempt
            self._ended.clear()
        self._start(lambda: self._work(profile))
        return attempt

    def close(self) -> None:
        """The server stops: a sign-out under way waits for nothing more, and is done."""
        self._closing.set()
        self._ended.wait(CLOSE_SECONDS)

    def _set(self, **values: object) -> None:
        with self._guard:
            if self._attempt is not None:
                self._attempt = replace(self._attempt, **values)  # type: ignore[arg-type]

    def _work(self, profile: aws_login.Profile) -> None:
        problem: Problem | None = Problem.FAILED
        try:
            problem = self._sign_out(profile)
        except Exception:  # never leave the page waiting for ever
            log.exception("The sign-out did not work")
        finally:
            self._sign_in.release()
            self._set(step=Step.OVER, problem=problem)
            self._ended.set()

    def _sign_out(self, profile: aws_login.Profile) -> Problem | None:
        """Why the sign-in is still there, or None."""
        cli = self._find_cli()
        self._set(cli=cli)
        unusable = aws_login.problem_of(cli)
        if cli is None or unusable is not None:
            return unusable  # nothing was stopped
        gone: list[bool] = []

        def remove() -> None:
            self._set(step=Step.REMOVING)
            with auth.signing_out():
                gone.append(aws_login.sign_out(cli, profile))

        if self._alone(remove):
            self._then()
        else:
            # IceDepot stops. The upload keeps its keys, to write its records and to give the
            # lock back; they end with the program.
            gone.append(aws_login.sign_out(cli, profile))
        return None if gone[-1] else Problem.FAILED

    def _alone(self, remove: Callable[[], None]) -> bool:
        """Run ``remove`` once nothing writes to the archive. False, and not run, when IceDepot
        stops before that."""
        until = self._clock() + self._wait_seconds
        cut = False
        while not self._closing.is_set():
            self._runner.hold_uploads(HELD)
            self._stop_delete()
            # The delete of one file does not run in the runner, but it holds the archive lock.
            if not marker.at_work() and self._runner.alone(remove):
                return True
            if self._clock() >= until:
                if cut:  # it does not end, but it has no keys
                    remove()
                    return True
                log.warning("The work under way did not end in time, so the sign-out cuts it")
                marker.give_back()
                auth.let_go()
                cut = True
                until = self._clock() + CUT_SECONDS
            if self._runner.wait(STEP_SECONDS):
                self._closing.wait(LOOK_SECONDS)
        return False


def add_sign_out_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    desk: SignOutDesk,
    sign_in_desk: SignInDesk,
    runner: ArchiveRunner,
    aws: Look,
    downloading: Callable[[], bool],
    *,
    system: str = sys.platform,
) -> None:
    csrf = csrf_token(settings.token)

    def render(request: Request, template: str, attempt: Attempt | None) -> HTMLResponse:
        profile = attempt.profile if attempt is not None else aws_login.read_profile()
        arn = profile.session or ""
        uploading = next((one for one in runner.reviews() if runner.uploading(one.id)), None)
        context = {
            "csrf": csrf,
            "csrf_field": CSRF_FIELD,
            "attempt": attempt,
            "Step": Step,
            "Problem": Problem,
            "person": aws_login.person,
            "profile": profile,
            "here": aws_login.signed_in_here(profile),
            "signing_in": sign_in_desk.busy,
            "uploading": uploading.request.folder if uploading is not None else None,
            "working": (runner.writing or marker.at_work()) and uploading is None,
            "downloading": downloading(),
            "user_arn": arn if sign_in.iam_user_name(arn) else "",
            "region": aws_login.known_region(profile),
            "seen": aws.now(),
            "live": template.startswith("_"),
            "cli_steps": setup_guide.cli_steps(system),
            "min_version": setup_guide.AWS_CLI_MIN_VERSION,
        }
        return templates.TemplateResponse(request, template, context)

    def asked_for(request: Request) -> Attempt | None:
        """The attempt the address names, or the one under way."""
        attempt = desk.view()
        if attempt is None:
            return None
        if not attempt.over:
            return attempt
        if request.query_params.get("run") != str(attempt.number):
            return None
        # Somebody may have signed in again since.
        back = attempt.problem is None and aws_login.signed_in_here(aws_login.read_profile())
        return None if back else attempt

    @app.get("/sign-out", response_class=HTMLResponse)
    def sign_out_page(request: Request) -> HTMLResponse:
        return render(request, "sign_out.html", asked_for(request))

    @app.get("/sign-out/live", response_class=HTMLResponse)
    def sign_out_live(request: Request) -> HTMLResponse:
        attempt = asked_for(request)
        if attempt is None:  # another server run, or a newer attempt that is over
            return HTMLResponse("", headers={"HX-Refresh": "true"})
        if request.query_params.get("mark") == attempt.step.value:
            return HTMLResponse("", headers={"HX-Reswap": "none"})
        return render(request, "_sign_out_live.html", attempt)

    @app.post("/sign-out")
    async def begin(request: Request) -> Response:
        if await form_fields(request, settings.token) is None:
            return REFUSED
        attempt = desk.begin()
        query = f"?run={attempt.number}" if attempt is not None else ""
        return RedirectResponse(f"/sign-out{query}", status_code=303)
