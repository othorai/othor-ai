# SPDX-License-Identifier: Apache-2.0
"""How much one request may send (0.61.17).

A request's body is refused before anything reads it: by its stated size, and, since that may be
missing or wrong, by counting what arrives. The pages that take files allow more, and only from
somebody signed in: anybody else has the default everywhere, so a stranger never fills the
server's disk with a form that would be refused anyway."""

from __future__ import annotations

from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MB = 1024 * 1024
DEFAULT = 2 * MB  # a form, a chat message, a logo (up to 1 MB), an API call
TOO_MUCH = "Too large to send at once."
# path -> (the most a signed-in person may send, what the refusal says)
ROUTES: dict[str, tuple[int, str]] = {
    "/setup/upload/files": (
        101 * MB,
        f"{TOO_MUCH} Add the files in smaller groups, each up to 25 MB.",
    ),
    "/setup/metrics/document": (26 * MB, "This file is too large. Files up to 25 MB."),
    "/ontology/document": (6 * MB, "This file is too large. Documents up to 5 MB."),
    "/look-back/new": (26 * MB, "This file is too large. Files up to 25 MB."),
}


class BodyLimit:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        stated = _stated(request)
        limit, said = DEFAULT, f"{TOO_MUCH}"
        if scope["path"] in ROUTES and (stated is None or stated > DEFAULT):
            more, words = ROUTES[scope["path"]]
            if await run_in_threadpool(_signed_in, request):
                limit, said = more, words
        if stated is not None and stated > limit:
            await (await _refusal(request, said))(scope, receive, send)
            return
        got, over, started = 0, False, False

        async def counted() -> Message:
            nonlocal got, over
            if over:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                got += len(message.get("body", b""))
                if got > limit:
                    over = True  # the reader stops here; its own answer is replaced below
                    return {"type": "http.disconnect"}
            return message

        async def answer(message: Message) -> None:
            nonlocal started
            if over and not started:
                return
            started = True
            await send(message)

        try:
            await self.app(scope, counted, answer)
        except Exception:
            if not over or started:
                raise
        if over and not started:
            await (await _refusal(request, said))(scope, receive, send)


def _stated(request: Request) -> int | None:
    raw = request.headers.get("content-length", "")
    return int(raw) if raw.isascii() and raw.isdigit() else None


def _signed_in(request: Request) -> bool:
    from othor.web.context import services
    from othor.web.security import session_cookie_name

    token = request.cookies.get(session_cookie_name(request))
    return services(request).auth.session_for(token) is not None


async def _refusal(request: Request, said: str) -> Response:
    from othor.web import errors

    def make() -> Any:
        return errors.too_large(request, said)

    return await run_in_threadpool(make)  # type: ignore[no-any-return]
