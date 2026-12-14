# SPDX-License-Identifier: Apache-2.0
"""One figure, one place (0.48 F4): a company whose data stopped (a frozen demo company, its last
night sealed under older rules) shows today's words without any new night. The sample's 1 Nov
night is made under figure style 8 and brief rules 10 (as 0.47.1 made it); every page then shows
the one goal wording of today, and nothing stored changes. Needs `make dev && make seed`."""

from __future__ import annotations

import contextlib
import copy
import re
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa

from othor.briefs import rules, values
from othor.briefs.models import BriefIssue
from othor.core.tenancy import tenant_scope
from tests.web.conftest import make_env, snapshot
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_same_counts import _text
from tests.web.test_sweep_web import build_night

OLD_STYLE, OLD_RULES = "8", "10"
_OLD: dict[str, Any] = {}


@contextlib.contextmanager
def old_rules() -> Iterator[None]:
    """Tonight's run as 0.47.1 made it: figure style 8 and brief rules 10, sealed in its context
    and written so."""
    was = (values.FIGURE_STYLE, rules.BRIEF_RULES)
    values.FIGURE_STYLE, rules.BRIEF_RULES = OLD_STYLE, OLD_RULES
    try:
        with values.figure_style(OLD_STYLE), rules.brief_rules(OLD_RULES):
            yield
    finally:
        values.FIGURE_STYLE, rules.BRIEF_RULES = was


@pytest.fixture
def frozen(sample, need_sources, tmp_path, tmp_path_factory):  # noqa: F811
    if "root" not in _OLD:
        root = tmp_path_factory.mktemp("frozen-night")
        with old_rules(), make_env(root) as e:
            cid, rid = build_night(e, sample)
            cookies = [copy.copy(c) for c in e.client.cookies.jar]
            at = e.clock.t
        _OLD.update(root=root, cid=cid, rid=rid, cookies=cookies, at=at)
    snapshot(_OLD["root"], tmp_path)
    with make_env(tmp_path, at=_OLD["at"]) as env:
        for c in _OLD["cookies"]:
            env.client.cookies.jar.set_cookie(copy.copy(c))
        yield env, env.host("indigothread"), _OLD["cid"], _OLD["rid"], env.app.state.services


def test_a_frozen_companys_old_words_show_todays_figures(frozen):
    env, h, cid, _rid, svc = frozen
    with svc.sf() as s, tenant_scope(cid):
        issue = s.scalars(sa.select(BriefIssue)).first()
        assert issue is not None
        stored = copy.deepcopy(dict(issue.body))
        bid = str(issue.brief_id)
    goals = " ".join(g["text"] for g in stored.get("goals") or [])
    # written by its own rules: the old goal wording, and no tokens
    assert "₹60 Cr target · tracking ₹56.7 Cr" in goals
    assert "tokens" not in stored

    page = _text(env.client.get(f"{h}/brief/{bid}?view=full").text)
    home = _text(env.client.get(h + "/home").text)
    assert "Net revenue FY27 · at today’s pace ₹56.7 Cr against the ₹60 Cr goal" in page
    # Home review (0.53): Home says the goal in its action plan row, its figures on lines apart
    assert "at today’s pace ₹56.7 Cr against the ₹60 Cr goal" in " ".join(home.split())
    for t in (page, home):
        assert "target · tracking" not in t
    # a goal row's likely range and chance stay as computed, in today's words (0.50: "likely
    # range", never "80% band")
    assert re.search(r"against the ₹60 Cr goal \(likely range ₹54\.1–59\.2 Cr\) · 5% likely", page)
    assert "80% band" not in page and "80% band" not in home

    # nothing stored changed: the page is written at display
    with svc.sf() as s, tenant_scope(cid):
        again = s.scalars(sa.select(BriefIssue).where(BriefIssue.id == issue.id)).one()
        assert again.body == stored


def test_a_frozen_companys_old_words_show_todays_plain_words(frozen):
    """0.49.3 (#294 #295): a night sealed before figure style 11 shows its tiles against their
    usual range in plain words, and two numbers that stopped moving together without the
    measure's name, with nothing stored changed."""
    env, h, cid, _rid, svc = frozen
    with svc.sf() as s, tenant_scope(cid):
        issue = s.scalars(sa.select(BriefIssue)).first()
        assert issue is not None
        stored = copy.deepcopy(dict(issue.body))
        bid = str(issue.brief_id)
    tiles = [t["comparison"]["text"] for t in stored.get("tiles") or []]
    assert any("band" in t for t in tiles)  # written by its own rules

    page = _text(env.client.get(f"{h}/brief/{bid}?view=full").text)
    home = _text(env.client.get(h + "/home").text)
    for t in (page, home):
        assert "vs band" not in t and "in band" not in t
    assert "its usual range" in page
    sweep = _text(env.client.get(h + "/sweep").text)
    assert "Correlation fell" not in sweep
    assert "moved together less" in sweep
    with svc.sf() as s, tenant_scope(cid):
        again = s.scalars(sa.select(BriefIssue).where(BriefIssue.id == issue.id)).one()
        assert again.body == stored
