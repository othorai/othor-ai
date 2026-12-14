# SPDX-License-Identifier: Apache-2.0
"""An Ask turn as a short job (Chat 2.0, 0.43, M43.7; plan section 6, step 2).

The question and Othor AI's placeholder are stored first (`othor.chat.ask.begin`); the turn then
runs beside the request, in the web process, and writes a progress line onto the placeholder as
each step starts ("Reading last night's results…", "Looking at Net revenue by region…"). The
panel and the Ask page show those lines through their 1-second poll and swap the answer in when
the placeholder becomes the turn. Not the worker's job table: the worker runs one job at a time,
so a question would wait behind a nightly run.

A turn that dies leaves its placeholder "lost" (the question, to ask again); one that never
reports back is treated as lost after `LOST_AFTER`. Under tests (`env` "test") the turn runs in
the request itself, so a reply lands with its answer."""

from __future__ import annotations

import contextvars
import datetime as dt
import logging
import threading
from typing import Any

log = logging.getLogger(__name__)

WAIT_S = 0.8  # the request waits this long: a quick turn lands with its answer, no progress flash
LOST_AFTER = dt.timedelta(minutes=3)
BACKGROUND: bool | None = None  # None: beside the request unless env is "test" (tests set it)
_RUNNING: dict[str, threading.Thread] = {}
_LOCK = threading.Lock()


def background(settings: Any) -> bool:
    if BACKGROUND is not None:
        return BACKGROUND
    return str(getattr(settings, "env", "")) != "test"


def is_lost(p: dict[str, Any], now: dt.datetime | None) -> bool:
    """A placeholder whose turn is gone: marked lost, or still pending long past `LOST_AFTER`."""
    kind = p.get("kind")
    if kind == "lost":
        return True
    if kind != "pending" or now is None:
        return False
    try:
        started = dt.datetime.fromisoformat(str(p.get("started")))
    except ValueError:
        return False
    if started.tzinfo is None:
        started = started.replace(tzinfo=dt.UTC)
    when = now if now.tzinfo is not None else now.replace(tzinfo=dt.UTC)
    return when - started > LOST_AFTER


def start(
    *,
    sf: Any,
    settings: Any,
    gateway: Any,
    company_id: Any,
    thread_id: Any,
    begun: Any,
    today: dt.date | None,
    actor: str,
    about: str = "",
    page: str = "",
) -> bool:
    """Run the begun turn beside the request; True when it finished within `WAIT_S`."""
    args = (sf, settings, gateway, company_id, thread_id, begun, today, actor, about, page)
    ctx = contextvars.copy_context()  # the request's formats (money, time zone) and tenant
    th = threading.Thread(target=ctx.run, args=(_work, *args), daemon=True, name="othor-turn")
    with _LOCK:
        _RUNNING[str(begun.message_id)] = th
    th.start()
    th.join(WAIT_S)
    return not th.is_alive()


def wait(message_id: Any, timeout: float = 60.0) -> None:
    """Tests and previews: until the turn for this placeholder is done."""
    with _LOCK:
        th = _RUNNING.get(str(message_id))
    if th is not None:
        th.join(timeout)


def _work(
    sf: Any,
    settings: Any,
    gateway: Any,
    company_id: Any,
    thread_id: Any,
    begun: Any,
    today: dt.date | None,
    actor: str,
    about: str,
    page: str = "",
) -> None:
    from othor import tools
    from othor.chat import ask
    from othor.core.models import Company
    from othor.core.tenancy import Repo, tenant_scope
    from othor.setup.models import ChatThread

    try:
        with sf() as s, tenant_scope(company_id):
            company = Repo(s).get(Company, company_id)
            t = Repo(s).get(ChatThread, thread_id)
            if company is None or t is None:
                return
            try:
                tctx = tools.Ctx(s, settings, company, today)
                ask.finish(
                    s,
                    gateway,
                    tctx,
                    t,
                    begun,
                    actor=actor,
                    about=about,
                    progress=ask.progress_writer(sf, company_id, begun.message_id),
                    page=page,
                )
                s.commit()
            except Exception:
                log.exception("chat turn failed", extra={"message": str(begun.message_id)})
                s.rollback()
                ask.lose(s, begun.message_id)
                s.commit()
    finally:
        with _LOCK:
            _RUNNING.pop(str(begun.message_id), None)
