# SPDX-License-Identifier: Apache-2.0
"""Cookies and CSRF.

- Session cookie: HttpOnly, SameSite=Lax, host-only (no Domain), Secure outside dev/test;
  named __Host-othor_session when Secure.
- CSRF: double submit. Every response carries an `othor_csrf` cookie (`__Host-othor_csrf` when
  Secure, 0.61.17: another host can't set it); every POST must send the same value as form field
  `csrf` or header `X-CSRF-Token` (htmx sets it from <body hx-headers>), and a POST whose Origin
  is another host is refused.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from othor.core.auth import csrf_ok, new_csrf_token
from othor.web.context import services


def secure(request: Request) -> bool:
    return services(request).settings.env not in ("dev", "test")


def session_cookie_name(request: Request) -> str:
    return "__Host-othor_session" if secure(request) else "othor_session"


def csrf_cookie_name(request: Request) -> str:
    return "__Host-othor_csrf" if secure(request) else "othor_csrf"


def set_cookie(
    request: Request,
    response: Response,
    name: str,
    value: str,
    max_age: int,
    *,
    http_only: bool = True,
) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=http_only,
        samesite="lax",
        secure=secure(request),
        path="/",
    )


def clear_cookie(request: Request, response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=secure(request), samesite="lax")


class CsrfCookieMiddleware(BaseHTTPMiddleware):
    """Make sure each browser has a CSRF token before it renders a form."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        name = csrf_cookie_name(request)
        token = request.cookies.get(name) or new_csrf_token()
        request.state.csrf = token
        response = await call_next(request)
        if request.cookies.get(name) != token:
            set_cookie(request, response, name, token, max_age=60 * 60 * 24 * 30)
        return response


def _from_elsewhere(request: Request) -> bool:
    """The browser says the post comes from another host. An install with one company has no
    neighbours and its proxy may rewrite the host, so there the token alone decides."""
    origin = request.headers.get("origin", "")
    if origin in ("", "null") or services(request).settings.tenancy == "single":
        return False
    said = urlsplit(origin).hostname
    own = (request.headers.get("host", ""), request.headers.get("x-forwarded-host", ""))
    return said not in {urlsplit(f"//{h.split(',')[0].strip()}").hostname for h in own if h}


async def check_csrf(request: Request) -> None:
    """Dependency for every POST route."""
    if _from_elsewhere(request):
        raise HTTPException(403, "This form expired. Reload the page and try again.")
    submitted = request.headers.get("x-csrf-token")
    if submitted is None:
        form = await request.form()
        value = form.get("csrf")
        submitted = value if isinstance(value, str) else None
    if not csrf_ok(request.cookies.get(csrf_cookie_name(request)), submitted):
        raise HTTPException(403, "This form expired. Reload the page and try again.")
