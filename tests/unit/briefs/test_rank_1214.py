# SPDX-License-Identifier: Apache-2.0
"""Brief rules 16 (owner, 14 Dec 2026, on Sunny Oak's Leadership brief):

- a step change that still holds, with no goal of its own, is due at the close of the month now
  running ("December close in 18 days"), as the other findings that cost money each month are:
  before, it had no date and ranked as beyond 90 days (×0.3), so a measured $1.2M step came 4th
  behind two Likely items;
- two findings that tell one story on two numbers (the same detector, breakdown, parts and
  window: "Grocery chain fell; Warehouse club's rise hid it" on order value and on net revenue)
  take one place: the higher-scoring is the item and the other rides with it as `also`.
"""

from __future__ import annotations

import datetime as dt

from othor.briefs import consequence, rank, rules

RUN = dt.date(2026, 12, 13)
SPEC = {
    "metrics": {
        "orders_value": {"name": "Order value", "family": "orders"},
        "net_revenue": {"name": "Net revenue", "family": "net_revenue"},
        "on_time_rate": {"name": "On-time shipping", "family": "on_time"},
        "receivables_open": {"name": "Receivables", "family": "receivables"},
    },
    "forecast": {"goals": []},
}


def _f(fp, money, detector="net_hiding_gross", metric="orders_value", state="assessed", **kw):
    return {
        "fingerprint": fp,
        "status": "open",
        "detector": detector,
        "metric": metric,
        "family": SPEC["metrics"][metric]["family"],
        "breakdown": kw.get("breakdown", "channel"),
        "breakdown_value": kw.get("breakdown_value"),
        "entities": kw.get("entities", ["Grocery chain", "Warehouse club"]),
        "window": kw.get("window", ["2026-10-01", "2026-11-30"]),
        "state": state,
        "confidence": kw.get("conf", "high" if state == "assessed" else None),
        "money": str(money),
        "first_seen": {"date": "2026-12-13"},
        "slots": kw.get("slots", {}),
        "text": {"consequence": kw.get("text", ""), "title": kw.get("title", fp)},
    }


def test_a_holding_step_is_due_at_the_month_close():
    step = _f("s", 1_200_000, "changepoint", "on_time_rate", "measured", entities=[],
              breakdown=None, text="it has held since the week of 5 Oct")  # fmt: skip
    with rules.brief_rules("16"):
        assert consequence.of(step, SPEC, RUN) == {
            "text": "December close in 18 days",
            "date": "2026-12-31",
        }
    with rules.brief_rules("15"):  # an issue made by rules 15 keeps the step's own words
        assert consequence.of(step, SPEC, RUN) == {
            "text": "It has held since the week of 5 Oct",
            "date": None,
        }


def test_the_sunny_oak_order_of_14_dec():
    """The owner's question: why is the Fact 4th? Money × urgency × how sure, with the step now
    due at the close: the $1.2M Fact ties the $1.25M Very likely fall (within 10%), and a tie goes
    to the measured one, so it leads; the Likely $1.74M due in 60 days follows them."""
    one = _f("o", 1_250_000)
    two = _f("n", 1_020_000, metric="net_revenue", conf="medium")
    conc = _f("c", 1_740_000, "concentration", "receivables_open", conf="medium",
              entities=["Pacific Crest"], breakdown="customer")  # fmt: skip
    step = _f("s", 1_200_000, "changepoint", "on_time_rate", "measured", entities=[],
              breakdown=None, text="it has held since the week of 5 Oct")  # fmt: skip
    with rules.brief_rules("15"):
        assert [f["fingerprint"] for f in rank.rank([one, two, conc, step], SPEC, RUN)] == [
            "o", "n", "c", "s",
        ]  # fmt: skip
    with rules.brief_rules("16"):
        live, also = rank.twins([one, two, conc, step], SPEC, RUN)
        got = [f["fingerprint"] for f in rank.rank(live, SPEC, RUN)]
    assert got == ["s", "o", "c"]
    assert also == {"o": ["n"]}


def test_twins_need_the_same_parts_and_window_on_another_number():
    a = _f("a", 1_250_000)
    b = _f("b", 1_020_000, metric="net_revenue", conf="medium")
    other_parts = _f("x", 900_000, metric="net_revenue", entities=["Web store", "Warehouse club"])
    other_window = _f("y", 900_000, metric="net_revenue", window=["2026-09-01", "2026-10-31"])
    same_number = _f("z", 800_000, breakdown="region")
    with rules.brief_rules("16"):
        live, also = rank.twins([a, b, other_parts, other_window, same_number], SPEC, RUN)
    assert [f["fingerprint"] for f in live] == ["a", "x", "y", "z"]
    assert also == {"a": ["b"]}
    # the higher score keeps the place, whichever number it is on
    big = _f("b2", 3_000_000, metric="net_revenue")
    with rules.brief_rules("16"):
        live, also = rank.twins([a, big], SPEC, RUN)
    assert [f["fingerprint"] for f in live] == ["b2"] and also == {"b2": ["a"]}
    # a finding the owner added to the brief is never folded away
    with rules.brief_rules("16"):
        live, also = rank.twins([a, b], SPEC, RUN, keep={"b"})
    assert [f["fingerprint"] for f in live] == ["a", "b"] and also == {}
    with rules.brief_rules("15"):
        live, also = rank.twins([a, b], SPEC, RUN)
    assert len(live) == 2 and also == {}


def test_an_old_issue_keeps_its_own_lead_words_when_todays_rules_order_it_otherwise():
    """An issue made by rules 15 is shown with today's words only where its items stand as they
    are: when rules 16 would choose or order them otherwise, its title and counts stay its own."""
    from othor.briefs.shown_issue import lead_kept

    stored = {"title": "A fell", "more_in_sweep": 3, "items": [{"fingerprint": "a"}]}
    old = {"title": "A fell", "more_in_sweep": 3, "items": [{"fingerprint": "a"}]}
    same = {"title": "A fell now", "more_in_sweep": 3, "items": [{"fingerprint": "a"}]}
    other = {"title": "S held", "more_in_sweep": 2, "items": [{"fingerprint": "s"}]}
    got = {**stored, "title": "S held", "more_in_sweep": 2}
    assert lead_kept(got, stored, old, other) == stored
    got = {**stored, "title": "A fell now"}
    assert lead_kept(got, stored, old, same)["title"] == "A fell now"


def test_the_issue_shows_one_item_with_the_other_number_and_counts_both_as_shown():
    """Assembled: the twin rides with the item (its number, title, money, fingerprint to open
    its own finding), "more in Sweep" doesn't count it again, and the night's facts place it at
    the item's place."""
    from othor import night_facts
    from othor.briefs.assemble import assemble
    from tests.unit.briefs.test_assemble import SPEC as A_SPEC
    from tests.unit.briefs.test_assemble import _points

    spec = {**A_SPEC, "metrics": {**A_SPEC["metrics"], **SPEC["metrics"]}}
    a = _f("a", 1_250_000, title="Grocery chain fell $1.25M")
    b = _f("b", 1_020_000, metric="net_revenue", conf="medium", title="Grocery chain fell $1.02M")
    for f in (a, b):
        f["change"], f["days_open"] = "New", 1
    version = {
        "name": "Leadership",
        "question": "Where do I step in?",
        "scope": {"metrics": ["orders_value", "net_revenue"], "exclude": {}},
        "headline": [],
        "ask_owner": "top_item",
        "goals": [],
        "time": "06:00",
    }

    def made(v: str) -> dict:
        with rules.brief_rules(v):
            return assemble(
                spec, version, run_date=RUN, findings=[dict(a), dict(b)], watches=[], goals=[],
                record=[], points=_points("dso", [50] * 12), sweep_counts={"findings": 2},
                tests=212,
            )  # fmt: skip

    got = made("16")
    assert [i["fingerprint"] for i in got["items"]] == ["a"]
    assert got["items"][0]["also"] == [
        {"fingerprint": "b", "metric": "Net revenue", "title": "Grocery chain fell $1.02M",
         "money": got["items"][0]["also"][0]["money"]},
    ]  # fmt: skip
    assert got["items"][0]["also"][0]["money"]
    assert got["more_in_sweep"] == 0
    issues = [{"brief_id": "L", "version": 1, "issue": got}]
    facts = {"a": {"tag": "New"}, "b": {"tag": "New"}}
    rec = night_facts.record(RUN, [a, b], facts, issues, briefs=[], sweep={})
    place = {r["fingerprint"]: r.get("briefs") for r in rec["findings"]}
    assert place == {"a": {"L": {"item": 1}}, "b": {"L": {"item": 1}}}
    was = made("15")
    assert [i["fingerprint"] for i in was["items"]] == ["a", "b"]
    assert "also" not in was["items"][0]
