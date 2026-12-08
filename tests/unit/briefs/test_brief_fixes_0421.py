# SPDX-License-Identifier: Apache-2.0
"""Fixes 0.42.1 (a design partner's Leadership brief PDFs of 27 Nov 2026, runs #116, #123, #130): an
insurer's night with two steps on two zones of one number, a group of partner banks gone quiet
and a good-news step.

1. Two steps on two parts of one number read alike ("Premium collected stepped down in the week
   of 13 Apr", twice, in the items, the chip, the Situation, the actions): text version 2 names
   the part (the Business Model's breakdown word), rules 6 names it in the chip and says each
   Situation sentence once.
3. The group gone quiet named the source by its key ("policy_db has no status…"), its usual gap as
   "1 → 1 d" under "Reorder gap", and "₹10.2 Cr a year outside view" beside ₹10.2 Cr.
4. Good news was counted and listed under "Needs attention" and as "open" in "Since yesterday".

A run sealed before (figure style 3, rules 5) replays with its own words (rule 2); a stored issue
is shown with the new words by `shown_issue`, without running the night again."""

from __future__ import annotations

import copy
import datetime as dt
from typing import Any

from othor.briefs import rules, shown_issue
from othor.briefs.assemble import assemble
from othor.briefs.values import figure_style
from othor.core import fmt
from othor.engine import sweep_text

RUN = dt.date(2026, 8, 1)
BANK_WORDS = {
    "noun": "partner bank",
    "plural": "partner banks",
    "did": "issued a policy",
    "doing": "issuing policies",
    "event": "policy",
}
SPEC: dict[str, Any] = {
    "metrics": {
        "premium_collected": {"name": "Premium collected", "unit": "inr", "family": "premium"},
        "policies_issued": {"name": "Policies issued", "unit": "count", "family": "policies"},
    },
    "breakdowns": {
        "zone": {"name": "Zone", "entity": False, "cap": 50},
        "partner_bank": {"name": "Partner bank", "entity": True, "cap": 50},
    },
    "probes": {
        "entities": {
            "partner_bank": {
                "source": "policy_db",
                "metric": "policies_issued",
                "active_values": ["active"],
                "words": BANK_WORDS,
            }
        }
    },
    "forecast": {
        "goals": [
            {
                "key": "premium_fy27",
                "metric": "premium_collected",
                "name": "Premium collected",
                "by": "2027-03-31",
                "target": "4000000000",
            }
        ]
    },
    "owners": [],
    "detectors": {"materiality_inr": "500000"},
}


def _step(fp: str, zone: str, before: str, after: str, money: str | None, **slots: Any) -> dict:
    return {
        "fingerprint": fp,
        "detector": "changepoint",
        "metric": "premium_collected",
        "family": "premium",
        "breakdown": "zone",
        "breakdown_value": zone,
        "direction": "up" if after > before else "down",
        "state": "measured",
        "confidence": None,
        "status": "open",
        "change": "Open · day 61",
        "days_open": 61,
        "first_seen": {"date": "2026-06-01"},
        "money": money,
        "entities": [],
        "slots": {
            "before": before,
            "after": after,
            "change_week": "2026-06-01",
            "weeks_held": 8,
            "unit": "inr",
            **slots,
        },
    }


def _quiet() -> dict:
    return {
        "fingerprint": "quiet",
        "detector": "missing_records",
        "metric": "policies_issued",
        "family": "entity:partner_bank",
        "breakdown": "partner_bank",
        "breakdown_value": None,
        "direction": "down",
        "state": "measured",
        "confidence": None,
        "status": "open",
        "change": "New",  # it titles the brief: the steps' own titles go to the Situation
        "days_open": 1,
        "first_seen": {"date": "2026-08-01"},
        "money": "102000000",
        "entities": ["Ganga Gramin Bank", "Kosi Bank"],
        "slots": {
            "count": 2,
            "quiet_days": 90,
            "total_12m": "102000000",
            "gap_lengthened_weeks": "0",
        },
        "evidence": [
            {
                "name": "Ganga Gramin Bank",
                "last": "2026-04-20",
                "silent_days": 102,
                "gap_before": {"from": 1, "to": 1},
                "last_12m": "62000000",
            },
            {
                "name": "Kosi Bank",
                "last": "2026-04-25",
                "silent_days": 97,
                "gap_before": {"from": 3, "to": 5},
                "last_12m": "40000000",
            },
        ],
    }


def _findings(style: str) -> list[dict]:
    out = [
        _step("himalayan", "Himalayan", "310000000", "250000000", "369000000"),
        _step("ganga", "Ganga", "300000000", "250000000", "377000000"),
        _quiet(),
        _step(
            "kaveri", "Kaveri", "200000000", "260000000", None, good_news=True, good_step="60000000"
        ),
    ]
    with fmt.money_style("INR"), figure_style(style):
        for f in out:
            f["text"] = sweep_text.words(f, SPEC)
    return out


VERSION = {
    "id": "b1",
    "number": 1,
    "name": "Leadership",
    "question": "Where do I need to step in?",
    "scope": {"metrics": None, "exclude": {}},
    "headline": [],
    "ask_owner": "top_item",
    "goals": [],
    "time": "06:00",
    # each item changed in the last week (a settled one leaves for "Still open")
    "previous": [
        {"fingerprint": fp, "since": "2026-07-30"}
        for fp in ("himalayan", "ganga", "quiet", "kaveri")
    ],
}


def _issue(style: str, rules_v: str, found: list[dict] | None = None) -> dict:
    with fmt.money_style("INR"), figure_style(style), rules.brief_rules(rules_v):
        return assemble(
            SPEC,
            dict(VERSION),
            run_date=RUN,
            findings=copy.deepcopy(found if found is not None else _findings(style)),
            watches=[],
            goals=[],
            record=[],
            points=[],
            sweep_counts={"findings": 4},
            tests=100,
        )


def _sentences(text: str) -> list[str]:
    import re

    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s]


# --- 1 · two parts' steps ------------------------------------------------------------------------


def test_the_bug_two_zones_steps_read_alike_in_a_run_sealed_before():
    """What the 0.42.0 nights stored (style 3, rules 5), as a replay must keep writing it."""
    b = _issue("3", "5")
    titles = [i["title"] for i in b["items"]]
    assert titles.count("Premium collected stepped down in the week of 1 Jun") == 2
    chips = [i["consequence"]["text"] for i in b["items"] if i["detector"] == "changepoint"]
    assert chips.count("Premium collected") >= 2
    s = _sentences(b["situation"])
    assert len(s) != len(set(s))  # the same sentence twice


def test_a_step_on_one_part_names_it_tonight():
    by = {f["fingerprint"]: f["text"] for f in _findings("4")}
    assert by["himalayan"]["title"] == (
        "Premium collected in the Himalayan zone stepped down in the week of 1 Jun"
    )
    assert (
        by["ganga"]["title"]
        == "Premium collected in the Ganga zone stepped down in the week of 1 Jun"
    )
    assert by["himalayan"]["question"]["text"] == (
        "What changed in premium collected in the Himalayan zone in the week of 1 Jun?"
    )
    assert by["himalayan"]["version"] == "2"
    # a run sealed before keeps text version 1 (rule 2)
    old = {f["fingerprint"]: f["text"] for f in _findings("3")}
    assert old["himalayan"]["title"] == "Premium collected stepped down in the week of 1 Jun"
    assert old["himalayan"]["version"] == "1"


def test_the_part_takes_the_business_models_word():
    zone = {"breakdown": "zone", "breakdown_value": "Himalayan"}
    assert sweep_text.part(zone, SPEC) == " in the Himalayan zone"
    assert sweep_text.part({**zone, "breakdown_value": "North Zone"}, SPEC) == " in North Zone"
    bank = {"breakdown": "partner_bank", "breakdown_value": "Kosi Bank"}
    assert sweep_text.part(bank, SPEC) == " for Kosi Bank"
    assert sweep_text.part({"breakdown": "x", "breakdown_value": "West"}, SPEC) == " in West"
    assert sweep_text.part({"breakdown": "", "breakdown_value": None}, SPEC) == ""


def test_tonights_issue_names_the_part_everywhere_and_says_each_sentence_once():
    b = _issue("4", "6")
    attention = [i for i in b["items"] if i.get("reads") != "good_news"]
    titles = [i["title"] for i in attention]
    assert len(titles) == len(set(titles))
    chips = {i["fingerprint"]: i["consequence"]["text"] for i in b["items"]}
    assert chips["himalayan"] == "Premium collected · Himalayan"
    assert chips["ganga"] == "Premium collected · Ganga"
    s = _sentences(b["situation"])
    assert len(s) == len(set(s))
    said = " ".join(a["text"] for a in b.get("actions") or [])
    assert "in the Himalayan zone" in said and "in the Ganga zone" in said
    assert "in the" in b["ask"]["text"] and "zone" in b["ask"]["text"]


# --- 3 · the group gone quiet --------------------------------------------------------------------


def _quiet_words(style: str, names: dict[str, str] | None = None) -> dict:
    f = _quiet()
    with fmt.money_style("INR"), figure_style(style), sweep_text.source_names(names or {}):
        return sweep_text.words(f, SPEC)


def test_a_quiet_group_names_no_source_key_and_says_its_gap_in_words():
    w = _quiet_words("4")
    assert "policy_db" not in str(w)
    assert w["why_unseen"] == (
        "Your data has no status for a partner bank that goes quiet, so no row shows it."
    )
    assert w["rows"]["headers"][3] == "Usual gap"
    assert [r[3] for r in w["rows"]["rows"]] == ["every day", "3 → 5 days"]
    # the card's money is the 12 months' total: no chip saying it again, never "outside view"
    assert w["consequence"] == ""
    named = _quiet_words("4", {"policy_db": "Policy records"})
    assert named["why_unseen"].startswith("Policy records has no status for a partner bank")


def test_a_quiet_group_sealed_before_replays_its_own_words():
    w = _quiet_words("3")
    assert w["why_unseen"].startswith("policy_db has no status")
    assert w["consequence"] == "₹10.2 Cr a year outside view"
    assert w["rows"]["headers"][3] == "Reorder gap" and w["rows"]["rows"][0][3] == "1 → 1 d"


def test_a_quiet_group_whose_money_differs_says_the_12_months():
    f = {**_quiet(), "money": "90000000"}
    with fmt.money_style("INR"), figure_style("4"):
        w = sweep_text.words(f, SPEC)
    assert w["consequence"] == "₹10.2 Cr over the last 12 months"


# --- 4 · good news apart -------------------------------------------------------------------------


def test_good_news_is_not_counted_as_open_tonight():
    b = _issue("4", "6")
    assert b["since"]["good news"] == 1
    assert b["since"]["open"] == 2 and b["since"]["new"] == 1
    old = _issue("3", "5")
    assert old["since"]["open"] == 3 and "good news" not in old["since"]


def test_the_page_groups_good_news_apart_and_says_so_in_since():
    from othor.web import brief_view as bvw

    b = _issue("3", "5")  # an issue as the partner's nights stored it
    attention, good = bvw.groups(b["items"])
    assert [i["fingerprint"] for i in good] == ["kaveri"]
    assert "kaveri" not in [i["fingerprint"] for i in attention]

    class _BV:
        body = b

    assert bvw.since_line(_BV()) == "1 new · 2 open · 1 good news"  # type: ignore[arg-type]


# --- a stored issue, shown today -----------------------------------------------------------------


def test_a_stored_issue_is_shown_with_the_new_words_without_a_rerun():
    stored_findings = _findings("3")
    stored = _issue("3", "5", stored_findings)
    with fmt.money_style("INR"):
        new = shown_issue.findings(stored_findings, SPEC, "3", {"policy_db": "Policy records"})
        b = shown_issue.body(stored, stored_findings, new, SPEC, style="3", rules_v="5")
    by = {i["fingerprint"]: i for i in b["items"]}
    assert by["himalayan"]["title"].startswith("Premium collected in the Himalayan zone stepped")
    assert by["ganga"]["title"].startswith("Premium collected in the Ganga zone stepped")
    assert by["himalayan"]["consequence"]["text"] == "Premium collected · Himalayan"
    assert by["quiet"]["consequence"]["text"] == ""
    s = _sentences(b["situation"])
    assert len(s) == len(set(s))
    assert "in the Himalayan zone" in b["situation"] and "in the Ganga zone" in b["situation"]
    assert b["title"] == stored["title"]  # the quiet group titles it: as stored
    said = " ".join(a["text"] for a in b.get("actions") or [])
    assert "in the Himalayan zone" in said and "in the Ganga zone" in said
    assert "zone" in b["ask"]["text"]
    # every number shown is the stored issue's: the money column and tags are untouched
    assert [i["money"] for i in b["items"]] == [i["money"] for i in stored["items"]]
    assert [i["change"] for i in b["items"]] == [i["change"] for i in stored["items"]]
    # the findings' panels: the source by its own name, the gap in words
    q = next(f for f in new if f["fingerprint"] == "quiet")["text"]
    assert q["why_unseen"].startswith("Policy records has no status")
    assert q["rows"]["headers"][3] == "Usual gap"
    # nothing stored changed
    assert (
        stored_findings[0]["text"]["title"] == "Premium collected stepped down in the week of 1 Jun"
    )


def test_a_sentence_othor_ai_or_a_later_version_wrote_stays_as_stored():
    stored_findings = _findings("3")
    stored = _issue("3", "5", stored_findings)
    stored["situation"] = "A sentence written another way. A sentence written another way."
    stored["items"][0]["title"] = "Reworded"
    with fmt.money_style("INR"):
        new = shown_issue.findings(stored_findings, SPEC, "3", {})
        b = shown_issue.body(stored, stored_findings, new, SPEC, style="3", rules_v="5")
    assert b["items"][0]["title"] == "Reworded"
    assert b["situation"] == "A sentence written another way."  # said once, words kept


def test_the_since_counts_of_a_stored_issue_put_good_news_apart():
    stored_findings = _findings("3")
    stored = _issue("3", "5", stored_findings)
    b = copy.deepcopy(stored)
    shown_issue.since(b, stored_findings, SPEC, VERSION, "5")
    assert b["since"]["open"] == 2 and b["since"]["good news"] == 1


def test_a_stored_title_from_a_part_step_names_the_part():
    stored_findings = _findings("3")
    for f in stored_findings:
        f["change"] = "New" if f["fingerprint"] == "ganga" else "Open · day 61"
    stored = _issue("3", "5", stored_findings)
    assert stored["title"] == "Premium collected stepped down in the week of 1 Jun."
    with fmt.money_style("INR"):
        new = shown_issue.findings(stored_findings, SPEC, "3", {})
        b = shown_issue.body(stored, stored_findings, new, SPEC, style="3", rules_v="5")
    assert b["title"] == "Premium collected in the Ganga zone stepped down in the week of 1 Jun."
    assert "in the Himalayan zone" in b["situation"]


def test_since_last_week_names_the_part_too():
    stored_findings = _findings("3")
    stored = _issue("3", "5", stored_findings)
    old = "Premium collected stepped down in the week of 1 Jun"
    stored["week"] = {
        "line": f"Last 7 days: 1 reported · 0 fixed · 2 still open · longest open: {old}, day 61",
        "longest": {"fingerprint": "himalayan", "title": old, "days": 61},
        "suggest": {
            "fingerprint": "himalayan",
            "text": f"Open 61 days, unchanged for 61: {old}. Set it aside for a week?",
        },
        "open": [{"fingerprint": "ganga", "title": old, "days": 61}],
        "fixed": [],
    }
    with fmt.money_style("INR"):
        new = shown_issue.findings(stored_findings, SPEC, "3", {})
        b = shown_issue.body(stored, stored_findings, new, SPEC, style="3", rules_v="5")
    w = b["week"]
    assert "longest open: Premium collected in the Himalayan zone stepped down" in w["line"]
    assert ": Premium collected in the Himalayan zone stepped down" in w["suggest"]["text"]
    assert w["open"][0]["title"].startswith("Premium collected in the Ganga zone")
