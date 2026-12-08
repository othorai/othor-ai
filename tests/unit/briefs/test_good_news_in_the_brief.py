# SPDX-License-Identifier: Apache-2.0
"""Good news in the brief (brief rules 3, 0.40; the 100-night run on 0.40, nights 017-018, 053,
066): a good-news item ranks after every item with money at risk, never keeps or takes a place
above one, so it never titles the brief or asks today while one exists; it gets no Action plan
step; it isn't an open problem (not in "N still open", the longest open, or "Set it aside for a
week?"); and a known pause the lead names isn't said twice. Briefs made by rules 2 are as
they were."""

from __future__ import annotations

import datetime as dt
import json

from othor.briefs import actions, rank, rules, since_week
from othor.briefs.assemble import situation_text
from tests.unit.briefs.test_actions import ASK, _item
from tests.unit.briefs.test_actions import SPEC as A_SPEC
from tests.unit.briefs.test_actions import _f as a_f
from tests.unit.briefs.test_rank import SPEC, _f
from tests.unit.briefs.test_since_week import BRIEF, D, meta, night
from tests.unit.briefs.test_since_week import f as sw_f

RUN = dt.date(2026, 11, 1)
CASH = _f(
    "cash",
    0,
    detector="changepoint",
    metric="order_book",
    family="orders",
    slots={"good_news": True, "good_step": "1250000"},
    first="2026-10-31",
)
CASH["money"] = None
RISK = _f("risk", 622000, detector="missing_records", metric="net_revenue", first="2026-10-30")


def test_risk_leads_good_news_whatever_yesterday_said():
    # yesterday the risk item was item 2 (the good news sat first): tonight risk leads
    previous = [
        {"fingerprint": "cash", "rank": 1, "score": "0"},
        {"fingerprint": "risk", "rank": 2, "score": "186600"},
    ]
    with rules.brief_rules("3"):
        got = rank.rank([CASH, RISK], SPEC, RUN, previous=previous)
        assert [f["fingerprint"] for f in got] == ["risk", "cash"]
        # a risk item kept in place never lets good news above it
        kept = [{"fingerprint": "risk", "rank": 2, "score": "186600"}]
        got = rank.rank([CASH, RISK], SPEC, RUN, previous=kept)
        assert [f["fingerprint"] for f in got] == ["risk", "cash"]
        # good news alone still makes the list
        assert [f["fingerprint"] for f in rank.rank([CASH], SPEC, RUN)] == ["cash"]


def test_rules_2_ranks_as_it_did():
    previous = [{"fingerprint": "cash", "rank": 1, "score": "0"}]
    with rules.brief_rules("2"):
        two = [f["fingerprint"] for f in rank.rank([CASH, RISK], SPEC, RUN, previous=previous)]
    with rules.brief_rules("3"):
        three = [f["fingerprint"] for f in rank.rank([CASH, RISK], SPEC, RUN, previous=previous)]
    assert three == ["risk", "cash"] and two[0] in ("risk", "cash")


def _actions(rules_v):
    good = a_f(
        "g1",
        "changepoint",
        "Cash balance stepped up in the week of 13 Jul",
        slots={"good_news": True},
        metric="freight",
    )
    risk = a_f("r1", "missing_records", "Shree Varada Textiles stopped invoicing on 12 Jul")
    with rules.brief_rules(rules_v):
        return actions.build(
            A_SPEC,
            {},
            items=[_item(good), _item(risk)],
            findings={"g1": good, "r1": risk},
            goals=[],
            goal_lines=[],
            watches=[],
            ask=ASK,
        )


def test_good_news_gets_no_action_step():
    assert [a["fingerprints"] for a in _actions("3")] == [["r1"]]
    assert [a["fingerprints"][0] for a in _actions("2")] == ["g1", "r1"]  # as before


def test_good_news_is_not_an_open_problem():
    tonight = [
        sw_f("long", days=16),
        sw_f("good", days=40, first="2026-10-16", money=None, slots={"good_news": True}),
    ]
    hist = {
        "nights": [
            night("2026-11-17", ["long", "open", "100000", "Worse", None, None]),
            night("2026-11-17", ["good", "open", None, "Open · day 32", None, None]),
        ],
        "meta": {"long": meta("long"), "good": meta("good", first="2026-10-16", money=None)},
    }
    with rules.brief_rules("3"):
        got = since_week.build({"metrics": {"net_revenue": {}}}, BRIEF, D, tonight, hist, [])
    assert got is not None
    assert got["counts"]["open"] == 1 and "1 still open" in got["line"]
    assert got["longest"]["fingerprint"] == "long"
    assert [r["fingerprint"] for r in got["open"]] == ["long"]
    assert got["suggest"]["fingerprint"] == "long"
    with rules.brief_rules("2"):
        old = since_week.build({"metrics": {"net_revenue": {}}}, BRIEF, D, tonight, hist, [])
    assert old is not None and old["counts"]["open"] == 2


def test_a_known_pause_is_said_once():
    lead = {
        "fingerprint": "s",
        "detector": "net_hiding_gross",
        "slots": {
            "fall": {"name": "South", "change": "-14000000"},
            "rise": {"name": "West"},
            "drill": {
                "share": "0.72",
                "accounts": [
                    {"name": "Tessora EU"},
                    {"name": "Skarfab", "paused": {"until": "2026-12-01"}},
                ],
            },
        },
        "text": {"title": "South fell"},
    }
    first = "Skarfab is on a known pause to 1 Dec (your answer, 30 Oct)."
    head = "Still open, day 4: Ravira Exports stopped invoicing on 9 Oct."
    with rules.brief_rules("3"):
        once = situation_text(first, head, [lead], [])
    with rules.brief_rules("2"):
        twice = situation_text(first, head, [lead], [])
    assert once.count("known pause") == 1 and "known pause to 1 Dec" in once
    assert twice.count("known pause") == 2  # rules 2: as it was


def test_the_chart_counts_open_items_as_the_line_does():
    """#210 (100-night test, 30 Nov 2026): the chart's last point is the "N still open" count;
    good news, tonight's or a past night's, is left out of both from rules 8 (rules 7 replays as
    it was)."""
    tonight = [
        sw_f("long", days=16),
        sw_f("good", days=40, first="2026-10-16", money=None, slots={"good_news": True}),
    ]
    good_then = {**meta("gone", first="2026-10-16", money=None), "good_news": True}
    nights = [
        night(
            (D - dt.timedelta(days=k)).isoformat(),
            ["long", "open", "100000", "Worse", None, None],
            ["good", "open", None, "Open", None, None],
            ["gone", "open", None, "Open", None, None],
        )
        for k in range(10, 0, -1)
    ]
    hist = {
        "nights": nights,
        "meta": {
            "long": meta("long"),
            "good": meta("good", first="2026-10-16", money=None),
            "gone": good_then,
        },
    }
    with rules.brief_rules("8"):
        got = since_week.build({"metrics": {"net_revenue": {}}}, BRIEF, D, tonight, hist, [])
    assert got is not None and got["counts"]["open"] == 1
    chart = json.loads(got["chart"]) if isinstance(got["chart"], str) else got["chart"]
    pts = chart["series"][0]["points"]
    assert pts[-1][1] == 1.0 and {v for _d, v in pts} == {1.0}
    with rules.brief_rules("7"):
        old = since_week.build({"metrics": {"net_revenue": {}}}, BRIEF, D, tonight, hist, [])
    assert old is not None
    was = json.loads(old["chart"]) if isinstance(old["chart"], str) else old["chart"]
    assert was["series"][0]["points"][-1][1] == 2.0  # tonight's good news counted, as then
