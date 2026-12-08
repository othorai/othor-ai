# SPDX-License-Identifier: Apache-2.0
"""One figure, one place (0.48 F4, owner 4 Dec 2026): on the sample company's 1 Nov night every
page that shows a goal shows the same projection, in the one goal wording, with the same status
word, and the Ask tool's answer (code only, no model) says the same. The counts each page shows
are `tests/web/test_same_counts.py`'s; the Enterprise pages (Forecasts, Weekly Digest, Discover,
Look back) are `othor_ee/tests/test_same_figures_ee.py`'s.

Also: a brief issue made tonight keeps its figures as tokens (figure style 10), and the page
fills them back to exactly the stored words. Needs `make dev && make seed`.
"""

from __future__ import annotations

import copy
import datetime as dt
import re

import sqlalchemy as sa

from othor import figures, tools
from othor.briefs import values
from othor.briefs.models import BriefIssue
from othor.core import figtrace
from othor.core.models import Company
from othor.core.tenancy import tenant_scope
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_same_counts import _text
from tests.web.test_sweep_web import night  # noqa: F401

PAGES = {
    "home": "/home",
    "ontology": "/ontology",
    "lights": "/home?panel=lights",
    "sweep": "/sweep",
    "briefs": "/brief",
}
TONE = {"off": "Off track", "risk": "At risk", "ok": "On track"}  # values.goal_tag (#319)


def pages(env, h) -> dict[str, str]:
    got = {}
    for key, path in PAGES.items():
        r = env.client.get(h + path)
        assert r.status_code == 200, path
        got[key] = _text(r.text)
    bid = re.search(r'href="/brief/([0-9a-f-]{36})"', env.client.get(h + "/brief").text)
    assert bid
    got["issue"] = _text(env.client.get(f"{h}/brief/{bid.group(1)}?view=full").text)
    return got


def test_every_page_says_each_goal_the_same_way(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    text = pages(env, h)
    with svc.sf() as s, tenant_scope(cid):
        goals = figures.goals_shown(s, svc.settings)
        company = s.get(Company, cid)
        card = tools.call(
            tools.Ctx(s, svc.settings, company, dt.date(2026, 11, 1)),
            "goal_status",
            {"goal": "net revenue"},
            actor="t",
        )
    g = goals["fy27_net_revenue"]
    words = values.goal_words(g["unit"], g["projection"], g["target"])
    assert words == "at today’s pace ₹56.7 Cr against the ₹60 Cr goal"
    # the one goal wording, the one projection: Home, the issue, the Business Model's goal row
    # and its proposal, the Ask tool's answer
    # Home review (0.53): Home says it in its action plan row, its figures on lines apart
    text["home"] = " ".join(text["home"].split())
    for key in ("home", "issue", "ontology"):
        said = set(re.findall(r"at today’s pace (₹[\d.]+ Cr) against the ₹60 Cr goal", text[key]))
        assert said == {"₹56.7 Cr"}, (key, said)
    assert words in " ".join(v for _, v in card.facts) + card.title
    # no other wording of a goal's projection on any page
    for key, t in text.items():
        for old in ("→ tracking", "heading for ₹", "lands near", " tracking ₹"):
            assert old not in t, (key, old)

    # the status word: the same on Home, the issue and the Business Model
    from othor.engine.forecast.goals_v2 import OFF_TRACK, ON_TRACK

    p = int(g["probability"])
    tone = "ok" if p >= ON_TRACK else ("off" if p <= OFF_TRACK else "risk")
    word = TONE[tone]
    assert word == "Off track"
    for key in ("home", "issue"):
        at = text[key].index(("Net revenue FY27 · " if key == "issue" else "") + words)
        assert word in text[key][max(0, at - 80) : at + 200], key
    assert f"· {word} · {p}% likely · {words}" in text["ontology"]
    assert card.data.get("state") and word.lower() in card.data["state"].replace("_", " ").lower()

    # the DSO goal: one projection on every page that shows it
    d = (
        goals["dso_under_45"]
        if "dso_under_45" in goals
        else next(x for k, x in goals.items() if k != "fy27_net_revenue")
    )
    dso = values.goal_words(d["unit"], d["projection"], d["target"])
    for key in ("issue", "ontology"):
        assert dso in text[key], (key, dso)


def test_a_brief_issue_keeps_its_figures_as_tokens_and_the_page_fills_them(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        issue = s.scalars(sa.select(BriefIssue)).first()
        assert issue is not None
        body = dict(issue.body)
    tk = body.get("tokens")
    assert tk and tk["figs"] and tk["at"]
    # every token says its value, unit and kind; a goal's wording is one token
    for spec in tk["figs"].values():
        assert {"kind", "args", "text"} <= set(spec)
    assert any(s["kind"] == "values.goal_words" for s in tk["figs"].values())
    # filled by today's formatter (the night's own style), the page shows exactly what is stored
    shown = copy.deepcopy(body)
    figtrace.shown(shown)
    assert shown == body
