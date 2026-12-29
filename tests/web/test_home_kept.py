# SPDX-License-Identifier: Apache-2.0
"""Home's warm path (0.61, speed): a night's findings' words and Home's Recently resolved are
kept in the process between pages, and never served stale: after a snooze, a mute or their undo,
Home is the same page as one drawn with nothing kept. Opening Home writes no event (Recently
resolved is keyed by the company's last recorded change). Needs `make dev && make seed`."""

from __future__ import annotations

import re

import sqlalchemy as sa

from othor.briefs import shown_issue
from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from othor.engine.models import Finding
from othor.web import run_cache
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _fresh(env, h: str) -> str:
    run_cache.clear()
    shown_issue.clear_kept()
    return _page(env, h)


def _page(env, h: str) -> str:
    text = env.client.get(h + "/home").text
    return re.sub(r'name="csrf" value="[^"]+"', "", text)  # the form token is the cookie's


def _events(svc, cid) -> int:
    with svc.sf() as s, tenant_scope(cid):
        return int(s.scalar(sa.select(sa.func.count()).select_from(Event)) or 0)


def test_home_is_never_served_stale(night):  # noqa: F811
    env, h, cid, rid, svc = night
    first = _fresh(env, h)
    n = _events(svc, cid)
    assert _page(env, h) == first  # kept: the same page
    assert _events(svc, cid) == n, "opening Home writes no event"
    with svc.sf() as s, tenant_scope(cid):
        fps = list(
            s.scalars(
                sa.select(Finding.fingerprint).where(
                    Finding.run_id == rid, Finding.status == "open"
                )
            )
        )
    assert len(fps) >= 2
    for action, fp in (("snooze", fps[0]), ("mute", fps[1]), ("undo", fps[0]), ("undo", fps[1])):
        tok = env.csrf(h + "/sweep")
        r = env.client.post(
            h + f"/sweep/finding/{fp}/{action}", data={"csrf": tok}, follow_redirects=False
        )
        assert r.status_code in (200, 303), (action, r.status_code)
        warm = _page(env, h)
        assert warm == _fresh(env, h), f"Home after {action} differs from a fresh one"


def test_a_nights_words_are_kept_between_pages(night, monkeypatch):  # noqa: F811
    env, h, *_ = night
    _fresh(env, h)
    made = []
    real = shown_issue.findings
    monkeypatch.setattr(shown_issue, "findings", lambda *a, **k: made.append(1) or real(*a, **k))
    env.client.get(h + "/home")
    env.client.get(h + "/sweep")
    assert made == []  # kept from the first page
    shown_issue.clear_kept()
    env.client.get(h + "/home")
    assert made == [1]


def test_recently_resolved_is_made_again_after_any_change(night, monkeypatch):  # noqa: F811
    """Kept while nothing changes; a snooze (any recorded change) makes it again."""
    from othor.web import todo_view

    env, h, cid, rid, svc = night
    run_cache.clear()
    made = []
    real = todo_view.history
    monkeypatch.setattr(todo_view, "history", lambda *a, **k: made.append(1) or real(*a, **k))
    env.client.get(h + "/home")
    env.client.get(h + "/home")
    assert made == [1]
    with svc.sf() as s, tenant_scope(cid):
        fp = s.scalars(
            sa.select(Finding.fingerprint).where(Finding.run_id == rid, Finding.status == "open")
        ).first()
    tok = env.csrf(h + "/sweep")
    env.client.post(h + f"/sweep/finding/{fp}/snooze", data={"csrf": tok}, follow_redirects=False)
    env.client.get(h + "/home")
    assert made == [1, 1]
    env.client.get(h + "/home")
    assert made == [1, 1]
