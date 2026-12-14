# SPDX-License-Identifier: Apache-2.0
"""Whose view this request renders (Members 2.0, 0.49).

A member sees their part of the business: the sign-in check (`othor.web.routes.pages.signed_in`)
puts their scope and id in this request's holder, and the loaders every page, partial and chat
tool reads through (Sweep's run view, the holds overlay, the figures) filter by it. The super
admin and admins leave it empty: the whole company, as before. A chat turn's thread copies the
request's context, so the tools it calls filter the same way.

The holder is a one-element list made fresh per request by the web middleware (as
`othor.core.fmt`'s), so a value set inside the sign-in dependency's thread is seen by the route's.
Outside a request (the nightly run, the worker, replay) nothing is set: the night never depends on
who is looking (non-negotiable 2)."""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class View:
    """A member's view: their scope (the brief-scope shape plus `only` and the switches) and who
    they are (their own snoozes and mutes). `preview`: an admin looking as this member (every
    action is refused while it lasts)."""

    scope: dict[str, Any]
    user_id: uuid.UUID | None = None
    name: str = ""
    preview: bool = False


_BOX: contextvars.ContextVar[list[View | None] | None] = contextvars.ContextVar(
    "othor_view_box", default=None
)
_FIXED: contextvars.ContextVar[View | None] = contextvars.ContextVar("othor_view", default=None)


def request_holder() -> contextvars.Token[list[View | None] | None]:
    """For the web middleware: a fresh holder for this request."""
    return _BOX.set([None])


def end_request(token: contextvars.Token[list[View | None] | None]) -> None:
    _BOX.reset(token)


def set_request_view(view: View | None) -> None:
    box = _BOX.get()
    if box is not None:
        box[0] = view


def current() -> View | None:
    """This request's member view, or None (the whole company)."""
    fixed = _FIXED.get()
    if fixed is not None:
        return fixed
    box = _BOX.get()
    return box[0] if box else None


def scope() -> dict[str, Any] | None:
    v = current()
    return dict(v.scope) if v is not None else None


@contextmanager
def as_view(view: View | None) -> Iterator[None]:
    """Inside a block (tests, a tool call made for a member outside a request)."""
    token = _FIXED.set(view)
    try:
        yield
    finally:
        _FIXED.reset(token)
