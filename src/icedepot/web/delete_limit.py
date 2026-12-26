# SPDX-License-Identifier: Apache-2.0
"""How long a sign-in lets the person delete (specs/delete-sign-in): ``/settings/delete-sign-in``.

The choice is kept in AWS (``core.delete_limit``), so this part asks AWS each time. The Settings
page itself does not: it loads this part after it opened, or links to it without JavaScript.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from icedepot import setup_guide
from icedepot.core import auth, delete_limit, status
from icedepot.core.readme import PROJECT_URL
from icedepot.web.archive import REFUSED, form_fields
from icedepot.web.file import wants_part
from icedepot.web.guide import USER_NAME_CHANGED
from icedepot.web.look import MfaCheck
from icedepot.web.security import CSRF_FIELD, csrf_token
from icedepot.web.settings import ServerSettings

log = logging.getLogger(__name__)

_ACCESS = f"{PROJECT_URL}/blob/main/docs/aws-access.md"
END_IT = f"{_ACCESS}#how-to-end-a-sign-in-at-aws"
LONGER = f"{_ACCESS}#how-long-a-sign-in-lasts"
OFFLINE = "AWS cannot be reached. This choice is kept in your AWS account, so try again later."
NOT_SIGNED_IN = "Sign in to AWS to see and change this. The choice is kept in your AWS account."
NOT_READ = "AWS did not say what is chosen now. Try again in a moment."


def add_delete_limit_routes(
    app: FastAPI,
    templates: Jinja2Templates,
    settings: ServerSettings,
    *,
    connect: Callable[[], auth.Connection] = auth.connect,
    mfa_on: MfaCheck = status.mfa_on,
) -> None:
    csrf = csrf_token(settings.token)

    def render(request: Request, context: dict[str, Any], code: int = 200) -> HTMLResponse:
        part = wants_part(request)
        return templates.TemplateResponse(
            request,
            "_delete_limit.html" if part else "delete_limit.html",
            {
                "part": part,
                "limits": delete_limit,
                "template_name": setup_guide.TEMPLATE_NAME,
                "update_steps": setup_guide.update_steps(),
                "guide_link": END_IT,
                "longer_link": LONGER,
                "name_changed_link": USER_NAME_CHANGED,
                "csrf": csrf,
                "csrf_field": CSRF_FIELD,
                **context,
            },
            code,
        )

    def found(connection: auth.Connection) -> dict[str, Any]:
        """What the page shows for this sign-in: the choice of now, or why there is none."""
        if connection.state is auth.SignIn.OFFLINE:
            return {"problem": OFFLINE}
        if connection.state is not auth.SignIn.READY or connection.identity is None:
            return {"problem": NOT_SIGNED_IN, "sign_in": True}
        limit = delete_limit.read(connection.sign_in_client("iam"), connection.identity.arn)
        if limit.state is delete_limit.State.UNKNOWN:
            return {"problem": NOT_READ}
        return {
            "limit": limit,
            "chosen": limit.choice,
            "mfa": mfa_on(connection),
            "duration": status.sign_in_duration(connection),
        }

    def save(choice: str) -> tuple[dict[str, Any], int]:
        connection = connect()
        context = found(connection)
        limit: delete_limit.Limit | None = context.get("limit")
        if limit is None or connection.identity is None:
            return context, 409
        if limit.state is delete_limit.State.OLD_SETUP:
            return context, 409  # the steps say what to do
        iam = connection.sign_in_client("iam")
        try:
            context["limit"] = delete_limit.choose(iam, connection.identity.arn, choice)
        except delete_limit.NotAChoice:
            return {**context, "error": delete_limit.NOT_A_CHOICE}, 400
        except delete_limit.NeedsNewSignIn:
            wanted = {"error": delete_limit.NEEDS_NEW_SIGN_IN, "sign_in": True, "chosen": choice}
            return {**context, **wanted}, 409
        except delete_limit.LimitError as error:
            log.warning("Delete sign-in not changed: %s", error.__cause__ or error)
            return {**context, "error": delete_limit.NO_ANSWER, "chosen": choice}, 409
        return {**context, "chosen": choice, "saved": True}, 200

    @app.get("/settings/delete-sign-in", response_class=HTMLResponse)
    def delete_sign_in(request: Request) -> HTMLResponse:
        return render(request, found(connect()))

    @app.post("/settings/delete-sign-in", response_class=HTMLResponse)
    async def save_delete_sign_in(request: Request) -> Response:
        fields = await form_fields(request, settings.token)
        if fields is None:
            return REFUSED
        context, code = await run_in_threadpool(save, fields.get("choice", ""))
        return render(request, context, code)
