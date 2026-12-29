# SPDX-License-Identifier: Apache-2.0
"""Pages agree with each other (the demo review, owner 21 Dec 2026; `pages_agree`): on the sample
company's 1 Nov night, Home, the Action plan, Sweep, its Detailed report and the Leadership brief
say the same counts and the same action rows. The Enterprise pages (Forecasts, Look back) are
`othor_ee/tests/test_pages_agree_ee.py`'s. Needs `make dev && make seed`."""

from __future__ import annotations

import re

from tests.web.pages_agree import problems
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_same_counts import _text
from tests.web.test_sweep_web import night  # noqa: F401

PAGES = {"home": "/home", "action": "/action-plan", "sweep": "/sweep"}


def core_pages(env, h) -> dict[str, str]:
    got = {}
    for key, path in PAGES.items():
        r = env.client.get(h + path)
        assert r.status_code == 200, path
        got[key] = _text(r.text)
    raw = env.client.get(h + "/sweep").text
    m = re.search(r'href="(/sweep/report[^"]*)"', raw)
    assert m
    got["report"] = _text(env.client.get(h + m.group(1).replace("&amp;", "&")).text)
    bid = re.search(r'href="/brief/([0-9a-f-]{36})"', env.client.get(h + "/brief").text)
    assert bid
    got["issue"] = _text(env.client.get(f"{h}/brief/{bid.group(1)}").text)
    return got


def test_home_action_plan_sweep_and_the_brief_agree(night):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    got = core_pages(env, h)
    for key in ("home", "action", "sweep", "report", "issue"):
        assert got[key], key
    assert problems(got) == []


HOME = "\n".join(
    [
        "Leadership brief",
        "Headline",
        "4 findings · goes out at 6:00 AM IST to 1 recipient",
        "₹8.44 Cr at stake across 9 items",
        "Today’s action plan",
        "1",
        "Call them",
        "₹1.4 Cr",
        "Suggested by Othor AI",
    ]
)


def test_each_rule_catches_its_disagreement():
    assert problems({"sweep": "Findings · 12", "report": "Findings\n13"})
    assert problems({"home": HOME, "report": "In a brief\n3"})
    assert problems({"home": HOME, "report": "In a brief\n2 needing you, 1 still open\n3"})
    assert not problems({"home": HOME, "report": "In a brief\n4 needing you, 2 still open\n6"})
    assert problems({"home": HOME, "issue": "What needs you\n· 3"})
    assert problems({"home": HOME, "action": "What matters most today\n1\nCall them\n₹1.2 Cr"})
    assert problems({"home": HOME, "action": "Nothing needs you today."})
    assert problems(
        {"forecasts": "0 numbers forecast\nat today’s pace ₹57.2 Cr against the ₹60 Cr goal"}
    )
    # #462: a pace from the run's simpler forecast says so, and the count does not read zero
    assert not problems(
        {
            "forecasts": "No full forecast in this run; goals use a simpler one\n"
            "at today’s pace ₹57.2 Cr against the ₹60 Cr goal"
        }
    )
    assert problems(
        {
            "forecasts": "at today’s pace ₹57.2 Cr against the ₹60 Cr goal",
            "lookback": "FY27 base case is ₹59.44 Cr (₹56.50–62.38 Cr)",  # the demo's words
        }
    )
    ok = {
        "home": HOME,
        "sweep": "Findings · 9",
        "report": "Findings\n9\nIn a brief\n4",
        "issue": "What needs you\n· 4",
        "action": "What matters most today\n1\nCall them\n₹1.4 Cr\nNothing to do",
    }
    assert problems(ok) == []
