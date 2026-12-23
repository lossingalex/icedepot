# SPDX-License-Identifier: Apache-2.0
"""The sign-in page (specs/aws-sign-in): ``/sign-in`` runs the AWS CLI's ``aws login`` in the
background, so only AWS's own page opens, and shows how far it is.

One sign-in runs at a time. An upload under way is not touched: it goes on with the sign-in it
started with, which this one never removes.
"""

from __future__ import annotations

import enum
import logging
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot import setup_guide
from icedepot.core import auth, aws_login, config, status
from icedepot.core.aws_login import Problem, Question
from icedepot.web.archive import REFUSED, form_fields
from icedepot.web.look import Look
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)

Connect = Callable[[], auth.Connection]
FindCli = Callable[[], aws_login.Cli | None]
CLOSE_SECONDS = 15.0


class SigningOut(Exception):
    """The person signs out at this moment: no sign-in starts."""


class Step(enum.Enum):
    STARTING = "starting"  # looking for the AWS CLI, then starting it
    BROWSER = "browser"  # AWS's page waits for the person
    CHECKING = "checking"  # signed in; asking AWS who it is
    OVER = "over"


@dataclass(frozen=True)
class Attempt:
    """One press of the button, as the page shows it."""

    number: int
    region: str
    step: Step = Step.STARTING
    cli: aws_login.Cli | None = None
    profile: aws_login.Profile | None = None
    page: str = ""
    question: Question | None = None
    answered: bool = False
    problem: Problem | None = None
    connection: auth.Connection | None = None
    region_kept: bool = True

    @property
    def over(self) -> bool:
        return self.step is Step.OVER

    @property
    def mark(self) -> str:
        """Changes whenever the page has something new to show."""
        known = (("p", self.page), ("q", self.question), ("a", self.answered))
        return self.step.value + "".join(letter for letter, there in known if there)


def start_thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="icedepot-sign-in", daemon=True).start()


class SignInDesk:
    """The one sign-in of the server."""

    def __init__(
        self,
        connect: Connect = auth.connect,
        *,
        find_cli: FindCli = aws_login.installed,
        start: Callable[[Callable[[], None]], None] = start_thread,
    ) -> None:
        self._connect = connect
        self._then: Callable[[], None] = lambda: None
        self._find_cli = find_cli
        self._start = start
        self._guard = threading.Lock()
        self._ended = threading.Event()
        self._ended.set()
        self._attempt: Attempt | None = None
        self._run: aws_login.LoginRun | None = None
        self._cancelled = False
        self._closed = False
        self._held = False  # while the person signs out

    def on_signed_in(self, then: Callable[[], None]) -> None:
        """What to call after each sign-in that worked."""
        self._then = then

    def view(self) -> Attempt | None:
        """The last attempt, with what the AWS CLI said until now."""
        with self._guard:
            attempt, run = self._attempt, self._run
        if attempt is None or run is None or attempt.step is not Step.BROWSER:
            return attempt
        seen = run.view()
        return replace(attempt, page=seen.page, question=seen.question, answered=seen.answered)

    @property
    def busy(self) -> bool:
        """Whether a sign-in is under way."""
        with self._guard:
            return self._attempt is not None and not self._attempt.over

    def hold(self) -> bool:
        """Let no sign-in start until ``release``. False when one is under way."""
        with self._guard:
            if self._held or (self._attempt is not None and not self._attempt.over):
                return False
            self._held = True
            return True

    def release(self) -> None:
        with self._guard:
            self._held = False

    def begin(self, region: str) -> Attempt:
        """Start a sign-in, unless one runs. Raises ValueError for an unknown region, and
        SigningOut."""
        if region not in aws_login.regions():
            raise ValueError("not a region of the list")
        with self._guard:
            last = self._attempt
            if last is not None and not last.over:
                return last
            if self._held:
                raise SigningOut
            attempt = Attempt(last.number + 1 if last is not None else 1, region)
            if self._closed:
                return replace(attempt, step=Step.OVER, problem=Problem.CANCELLED)
            self._attempt = attempt
            self._run = None
            self._cancelled = False
            self._ended.clear()
        self._start(self._work)
        return attempt

    def cancel(self, number: int) -> None:
        """Stop attempt ``number``, unless it is over or already signed in."""
        with self._guard:
            if self._attempt is None or self._attempt.number != number:
                return
            self._cancelled = True
            if self._run is not None:
                self._run.cancel()

    def answer(self, number: int, question: Question, replace_it: bool) -> None:
        """Answer the question attempt ``number`` showed. Nothing when it is not asked any
        more."""
        with self._guard:
            run = self._run
            if self._attempt is None or self._attempt.number != number or run is None:
                return
        run.answer(question, replace_it)

    def close(self) -> None:
        """Stop the AWS CLI with the server: nothing would wait for it any more."""
        with self._guard:
            self._closed = True
            number = self._attempt.number if self._attempt is not None else 0
        self.cancel(number)
        self._ended.wait(CLOSE_SECONDS)

    def _set(self, **values: object) -> None:
        with self._guard:
            if self._attempt is not None:
                self._attempt = replace(self._attempt, **values)  # type: ignore[arg-type]

    def _work(self) -> None:
        problem: Problem | None = Problem.FAILED
        try:
            problem = self._sign_in()
        except Exception:  # never leave the page waiting for ever
            log.exception("The sign-in did not work")
        finally:
            self._set(step=Step.OVER, problem=problem)
            self._ended.set()

    def _sign_in(self) -> Problem | None:
        """Why nobody is signed in, or None."""
        cli = self._find_cli()
        profile = aws_login.read_profile()
        self._set(cli=cli, profile=profile)
        unusable = aws_login.problem_of(cli)
        if cli is None or unusable is not None:
            return unusable
        if profile.other_kind:
            return Problem.OTHER_KIND
        with self._guard:
            if self._cancelled or self._attempt is None:
                return Problem.CANCELLED
            region = self._attempt.region
            through = aws_login.sign_in_region(cli, profile, region)
            run = self._run = aws_login.LoginRun(cli, through)
            self._attempt = replace(self._attempt, step=Step.BROWSER)
        ended = run.run()
        if ended.problem is not None:
            return ended.problem
        self._set(step=Step.CHECKING)
        try:
            aws_login.keep_region(region)
        except (config.ConfigError, OSError) as error:
            log.warning("Sign-in: the region cannot be saved: %s", error)
            self._set(region_kept=False)
        self._set(connection=self._connect())
        self._then()  # still CHECKING: once it is over, the whole page says who is signed in
        return None


def add_sign_in_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    desk: SignInDesk,
    aws: Look,
    last: Callable[[], status.Overview | None],
    *,
    system: str = sys.platform,
) -> None:
    """``last`` is what AWS last answered to any page or upload, as the menu shows it."""
    csrf = csrf_token(settings.token)

    def render(
        request: Request, template: str, attempt: Attempt | None, code: int = 200, error: str = ""
    ) -> HTMLResponse:
        profile = aws_login.read_profile()
        context = {
            "csrf": csrf,
            "csrf_field": CSRF_FIELD,
            "attempt": attempt,
            "error": error,
            "Step": Step,
            "Problem": Problem,
            "person": aws_login.person,
            "profile": attempt.profile if attempt and attempt.profile else profile,
            "regions": aws_login.regions(),
            "known": aws_login.known_region(profile),
            "signed_in_here": not profile.other_kind and aws_login.signed_in_here(profile),
            "live": template.startswith("_"),
            "seen": aws.now(),
            "now": newest.connection if (newest := last()) is not None else None,
            "cli_missing": attempt is None and not aws_login.places(system),
            "cli_steps": setup_guide.cli_steps(system),
            "min_version": setup_guide.AWS_CLI_MIN_VERSION,
        }
        return templates.TemplateResponse(request, template, context, code)

    def asked_for(request: Request) -> Attempt | None:
        """The attempt the address names, or the one under way."""
        attempt = desk.view()
        if attempt is None:
            return None
        if not attempt.over:
            return attempt
        if request.query_params.get("run") != str(attempt.number):
            return None
        # The person may have signed out since.
        found = attempt.connection
        was = found is not None and found.somebody
        gone = was and not aws_login.signed_in_here(aws_login.read_profile())
        return None if gone else attempt

    @app.get("/sign-in", response_class=HTMLResponse)
    def sign_in_page(request: Request) -> HTMLResponse:
        return render(request, "sign_in.html", asked_for(request))

    @app.get("/sign-in/live", response_class=HTMLResponse)
    def sign_in_live(request: Request) -> HTMLResponse:
        attempt = asked_for(request)
        if attempt is None:  # another server run, or a newer attempt that is over
            return HTMLResponse("", headers={"HX-Refresh": "true"})
        if request.query_params.get("mark") == attempt.mark:
            return HTMLResponse("", headers={"HX-Reswap": "none"})
        return render(request, "_sign_in_live.html", attempt)

    def back(attempt: Attempt | None) -> Response:
        query = f"?run={attempt.number}" if attempt is not None else ""
        return RedirectResponse(f"/sign-in{query}", status_code=303)

    @app.post("/sign-in", response_class=HTMLResponse)
    async def begin(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        try:
            attempt = desk.begin(fields.get("region", ""))
        except ValueError:
            error = "Choose the region of your archive in the list."
            return await run_in_threadpool(render, request, "sign_in.html", None, 400, error)
        except SigningOut:
            return RedirectResponse("/sign-out", status_code=303)
        return back(attempt)

    def number(fields: dict[str, str]) -> int:
        given = fields.get("run", "")
        return int(given) if given.isascii() and given.isdigit() and len(given) < 10 else 0

    @app.post("/sign-in/answer")
    async def answer(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        question = Question(fields.get("old", ""), fields.get("new", ""))
        if fields.get("replace") in {"yes", "no"}:
            desk.answer(number(fields), question, fields["replace"] == "yes")
        return back(desk.view())

    @app.post("/sign-in/cancel")
    async def cancel(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        desk.cancel(number(fields))
        return back(desk.view())
