# SPDX-License-Identifier: Apache-2.0
"""0.51 "Night facts": one record per night of each finding's tag, first night, nights open and
place in each brief, and the night's lead and counts. Pure and made once (`othor.night_facts`);
the brief reads the same facts by brief rules 13."""

from __future__ import annotations

import datetime as dt

from othor import night_facts as nf
from othor.briefs import rules, title

D = dt.date(2026, 11, 24)


def _f(fp, change="Open · day 3", money="1000000", first="2026-11-22", **more):
    days = (D - dt.date.fromisoformat(first)).days + 1
    return {
        "fingerprint": fp,
        "status": "open",
        "detector": "changepoint",
        "metric": "scans_away_share",
        "breakdown_value": None,
        "series": ["scans_away_share", "week", "", ""],
        "entities": [],
        "state": "measured",
        "confidence": None,
        "money": money,
        "first_seen": {"date": first},
        "days_open": days,
        "change": change,
        "slots": {},
        "text": {"title": f"Finding {fp} moved ₹1 Cr at North"},
        **more,
    }


# --- #296: a total that tells what a breakdown told last night keeps its age -------------------


def test_a_total_that_absorbed_last_nights_breakdown_keeps_its_first_night():
    north_prev = {**_f("north", first="2026-11-18"), "breakdown_value": "North"}
    total = _f("total", change="New", money="3130022.15", first="2026-11-24")
    north_now = {
        **north_prev,
        "status": "merged",
        "change": "Merged",
        "merged": {
            "date": "2026-11-24",
            "as": "scans_away_share (changepoint)",
            "open_from": "2026-11-18",
            "open_to": "2026-11-23",
        },
    }
    facts = nf.finding_facts([total, north_now], [north_prev], D)
    got = facts["total"]
    assert got["first_night"] == "2026-11-18"
    assert got["nights_open"] == 7  # open on each of the 7 nights, never "day 1" or "day 2"
    assert got["tag"] == "Worse"  # against the breakdown's money last night (₹10 L → ₹31.3 L)
    assert got["money_before"] == "1000000"
    assert "north" not in facts  # folded: no tag of its own
    # the next night the engine says "Open · day 2"; the record still counts from the 18th
    nxt = {**total, "change": "Open · day 2", "first_seen": {"date": "2026-11-24"}, "days_open": 2}
    later = nf.finding_facts([nxt, north_now], [total, north_now], D + dt.timedelta(days=1))
    assert later["total"]["nights_open"] == 8
    assert nf.apply([nxt], later)[0]["change"] == "Open · day 8"


def test_folded_and_back_on_its_own_came_back():
    """#317 b: New 31 Aug, folded 7 Sep, New again 14 Sep: it came back, with its first night."""
    was = {
        **_f("x", first="2026-08-31"),
        "status": "merged",
        "merged": {"date": "2026-09-07", "as": "aov (changepoint)"},
    }
    now = _f("x", change="New", first="2026-11-24")
    got = nf.finding_facts([now], [was], D)["x"]
    assert got["tag"] == "Came back"
    assert got["first_night"] == "2026-08-31"
    assert nf.apply([now], {"x": got})[0]["change"] == "Came back"


def test_folded_some_nights_ago_and_back_on_its_own_came_back():
    """#337 (brief rules 15; the 100-night run of 7 Dec 2026, nights 038–052): 'Order value
    stepped up in the week of 6 Jul' was New 31 Aug, folded into Average order value 7 Sep, and
    its own check went quiet, so it was carried one night only; back on its own 14 Sep it read
    New again, as the night before knew nothing of it. The stored nights (the context's history)
    still do: its last row says folded."""
    history = {
        "nights": [
            {"date": "2026-09-06", "rows": [["x", "open", "1", "Open · day 7", None, None]]},
            {"date": "2026-09-07", "rows": [["x", "merged", "1", "Merged", None, "2026-09-07"]]},
            {"date": "2026-09-13", "rows": [["aov", "open", "1", "Open · day 7", None, None]]},
        ],
        "meta": {"x": {"first_seen": "2026-08-31"}, "aov": {"first_seen": "2026-09-07"}},
    }
    now = _f("x", change="New", first="2026-11-24")
    got = nf.finding_facts([now], [], D, history)["x"]
    assert (got["tag"], got["first_night"]) == ("Came back", "2026-08-31")
    # a finding last seen open (then resolved and gone) is the engine's to call; rules 14 kept New
    gone = {**history, "nights": history["nights"][:1]}
    assert nf.finding_facts([now], [], D, gone)["x"]["tag"] == "New"
    with rules.brief_rules("14"):
        assert nf.finding_facts([now], [], D, history)["x"]["tag"] == "New"


def test_facts_that_are_the_engines_leave_the_finding_as_it_is():
    a = _f("a")
    facts = nf.finding_facts([a], [a], D)
    assert facts["a"] == {
        "tag": "Still open",
        "status": "open",
        "first_night": "2026-11-22",
        "nights_open": 3,
        "money": "1000000",
        "money_before": "1000000",
    }
    assert nf.apply([a], facts)[0] is a


# --- #315 and #308: one lead rule; the lead is item 1 -------------------------------------------


def test_better_leads_when_it_is_the_nights_only_change():
    """#315: 'Still open, day 56' over an item tagged Better."""
    top = _f("top", change="Better", first="2026-09-30")
    rest = _f("rest", money="500000")
    lead, changed = nf.choose_lead([top, rest])
    assert lead is top and changed
    with rules.brief_rules("13"):
        assert not title.lead_headline([top, rest]).startswith("Still open")
    with rules.brief_rules("12"):  # the issue rules 12 made (replay)
        assert title.lead_headline([top, rest]).startswith("Still open, day 56: ")


def test_the_highest_ranked_change_leads_and_none_changed_says_still_open():
    top, new = _f("top"), _f("new", change="New", money="500000", first="2026-11-24")
    assert nf.choose_lead([top, new]) == (new, True)
    assert nf.choose_lead([top, _f("b", money="10")]) == (top, False)
    with rules.brief_rules("13"):
        assert title.lead_headline([top]) == "Still open, day 3: Finding top moved ₹1 Cr at North."


def test_good_news_never_leads_while_money_is_at_risk():
    good = {**_f("g", change="New", first="2026-11-24"), "slots": {"good_news": True}}
    risk = _f("r")
    assert nf.choose_lead([risk, good]) == (risk, False)
    assert nf.choose_lead([good]) == (good, True)


# --- the record -------------------------------------------------------------------------------


def _issue(bid, items, still=(), lead=None, since=None, name="Leadership"):
    body = {
        "brief": {"name": name},
        "items": [{"fingerprint": fp} for fp in items],
        "still_open": [{"fingerprint": fp} for fp in still],
        "since": since or {},
        "quiet": not items,
    }
    if lead:
        body["lead"] = lead
    return {"brief_id": bid, "version": 1, "issue": body}


def test_the_record_holds_each_findings_place_and_the_nights_lead_and_counts():
    a, b, c = _f("a", money="3"), _f("b", change="New", money="2", first="2026-11-24"), _f("c")
    gone = {
        **_f("gone"),
        "status": "resolved",
        "change": "Resolved",
        "resolved": {"date": D.isoformat(), "reason": "Cleared by data"},
    }
    found = [a, b, c, gone]
    issues = [
        _issue("one", ["b", "a"], still=["c"], lead="b", since={"new": 1, "open": 2}),
        _issue("two", ["a"], name="South"),
    ]
    rec = nf.make(
        D,
        {"previous_findings": [a, c], "briefs": [{"id": "two"}, {"id": "one", "default": True}]},
        found,
        issues,
        {"coverage": [], "tests": 40},
    )
    assert rec["night"]["lead"] == "b" and rec["night"]["lead_brief"] == "one"
    assert rec["night"]["counts"] == {
        "open": 3,
        "new": 1,
        "worse": 0,
        "better": 0,
        "came_back": 0,
        "still_open": 2,
        "closed": 1,
    }
    assert rec["night"]["tests"] == 40
    by = nf.by_fingerprint(rec)
    assert by["a"]["briefs"] == {"one": {"item": 2}, "two": {"item": 1}}
    assert by["c"]["briefs"] == {"one": {"still_open": True}}
    assert by["a"]["rank"] == 1 and "rank" not in by["gone"]
    assert by["gone"]["tag"] == "Closed" and by["gone"]["closed"] == D.isoformat()
    assert by["b"]["changed"] == {"what": "first seen"}
    assert rec["briefs"]["two"]["lead"] == "a"  # an issue before rules 13: its first item
    assert nf.lead(rec) == "b" and nf.lead(rec, "two") == "a"
    assert nf.word(rec, a) == "Open · day 3" and nf.word(rec, gone) == "Resolved"


def test_the_record_is_the_same_bytes_from_the_same_files():
    from othor.ontology.compiler.api import canonical

    a = _f("a")
    args = (D, {"previous_findings": [a]}, [a], [_issue("one", ["a"])], {"tests": 3})
    assert canonical(nf.make(*args)) == canonical(nf.make(*args))


# --- #388 (brief rules 17): folded into a finding already open on its own -----------------------


def test_folded_into_a_finding_already_open_keeps_its_own_age():
    """Sunny Oak: the order-value item New on 1 Dec read "Still open, day 7" on 2 Dec, when an
    older finding was folded into it. It began before the fold, so it keeps its own age."""
    day2 = dt.date(2026, 12, 2)
    aov_prev = _f("aov", change="New", first="2026-12-01")
    older_prev = {**_f("older", first="2026-11-26"), "metric": "orders_value"}
    aov = {**aov_prev, "change": "Open · day 2"}
    older = {
        **older_prev,
        "status": "merged",
        "change": "Merged",
        "merged": {"date": "2026-12-02", "fingerprint": "aov", "open_from": "2026-11-26"},
    }
    got = nf.finding_facts([aov, older], [aov_prev, older_prev], day2)["aov"]
    assert (got["first_night"], got["nights_open"]) == ("2026-12-01", 2)
    with rules.brief_rules("16"):  # an issue made before keeps the age it showed
        old = nf.finding_facts([aov, older], [aov_prev, older_prev], day2)["aov"]
    assert (old["first_night"], old["nights_open"]) == ("2026-11-26", 7)


def test_a_fold_from_before_the_finding_began_gives_it_no_age():
    day2 = dt.date(2026, 12, 2)
    aov_prev = _f("aov", change="New", first="2026-12-01")
    aov = {**aov_prev, "change": "Open · day 2"}
    long_ago = {
        **_f("older", first="2026-11-10"),
        "status": "merged",
        "change": "Merged",
        "merged": {"date": "2026-11-20", "as": "scans_away_share (changepoint)"},
    }
    got = nf.finding_facts([aov, long_ago], [aov_prev, long_ago], day2)["aov"]
    assert got["nights_open"] == 2
