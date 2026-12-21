# SPDX-License-Identifier: Apache-2.0
"""Fixes 0.42.2 (a design partner's brief PDFs and a long read's review, 28 Nov 2026), text
version 3 at figure style 5; a run sealed before (style 4) keeps its words (replay).

- #182 one partner bank gone quiet: its reasons and rhythm in the entity's own words; the tax-id
  reason only where the entity has a tax-id column; the chart's gap says "no policies".
- #185 a thing's plain singular ("policy", never "policie").
- #187 a name ending in s owns with an apostrophe alone ("Ravira Exports’ orders")."""

from __future__ import annotations

import copy
import re
from typing import Any

import pytest

from othor.briefs.values import figure_style
from othor.engine import sweep_text
from tests.unit.briefs.test_brief_fixes_0421 import BANK_WORDS, SPEC


def _one_quiet(name: str = "FEDFINA", family: str = "entity:partner_bank") -> dict[str, Any]:
    return {
        "fingerprint": "one",
        "detector": "missing_records",
        "metric": "policies_issued",
        "family": family,
        "breakdown": "partner_bank",
        "breakdown_value": name,
        "direction": "down",
        "state": "not_determinable",
        "confidence": None,
        "status": "open",
        "money": "963000",
        "entities": [name],
        "slots": {
            "name": name,
            "last": "2026-06-30",
            "gap_days": 17,
            "median_days": 1,
            "min_days": 1,
            "max_days": 18,
            "years": 1.2,
        },
        "reasons": [
            {"key": "competitor", "text": "moved to a competitor"},
            {"key": "on_hold", "text": "on hold"},
            {"key": "billing_moved", "text": "billing moved to another entity", "check": {}},
        ],
    }


def _measured(w: dict[str, Any]) -> dict[str, str]:
    return dict(w["measured"])


def test_a_quiet_partner_bank_in_its_own_words() -> None:
    w = sweep_text.words(_one_quiet(), SPEC)
    assert w["version"] == "3"
    texts = [r["text"] for r in w["reasons"]]
    assert texts == ["Moved to a competitor", "On hold"]  # no tax-id column: no billing reason
    assert "tax ids" not in str(w["reasons"])
    assert w["reasons"][1]["settle"] == "Needs an answer from whoever looks after the partner bank"
    assert _measured(w)["Usual rhythm"] == "Every day, gaps of 1–18 days over 1.2 years"


def test_a_tax_id_column_keeps_the_billing_reason() -> None:
    f = _one_quiet()
    f["reasons"][2]["check"] = {"kind": "same_identity", "found": []}
    w = sweep_text.words(f, SPEC)
    assert [r["text"] for r in w["reasons"]][-1] == "Billing moved to another entity"


def test_a_run_sealed_before_keeps_its_words() -> None:
    with figure_style("4"):
        w = sweep_text.words(_one_quiet(), SPEC)
    assert w["version"] == "2"
    assert len(w["reasons"]) == 3
    assert w["reasons"][1]["settle"] == "Needs an answer from the account’s owner"
    assert _measured(w)["Usual rhythm"] == "Every day (1–18) over 1.2 years"


def test_a_customer_ending_in_s_owns_with_an_apostrophe() -> None:
    spec = copy.deepcopy(SPEC)
    spec["probes"]["entities"]["partner_bank"].pop("words")  # plain customers
    w = sweep_text.words(_one_quiet("Ravira Exports"), spec)
    assert (
        w["question"]["text"] == "Have Ravira Exports’ orders moved elsewhere, or are they on hold?"
    )
    with figure_style("4"):
        old = sweep_text.words(_one_quiet("Ravira Exports"), spec)
    assert old["question"]["text"].startswith("Have Ravira Exports’s orders")


def test_singular_of_a_table() -> None:
    assert sweep_text._singular("policies") == "policy"
    with figure_style("4"):
        assert sweep_text._singular("policies") == "policie"  # as the run wrote it (replay)


def test_bank_words_unchanged() -> None:
    assert BANK_WORDS["event"] == "policy"


# --- #183 a count's step in whole figures; a step up with no good direction isn't "at risk" -----


def _step_up(**kw: Any) -> dict[str, Any]:
    f = {
        "fingerprint": "leads",
        "detector": "changepoint",
        "metric": "policies_issued",
        "family": "policies",
        "direction": "up",
        "state": "measured",
        "money": "4030000000",
        "money_basis": "linked money at risk",
        "slots": {
            "before": "28537.2",
            "after": "38551.3",
            "change_week": "2026-05-11",
            "weeks_held": 9,
            "unit": "count",
        },
    }
    f.update(kw)
    return f


def test_a_count_step_in_whole_figures() -> None:
    w = sweep_text.words(_step_up(), SPEC)
    assert "From 28,537 to 38,551" in w["line"]
    with figure_style("4"):
        assert "From 28,537.2 to 38,551.3" in sweep_text.words(_step_up(), SPEC)["line"]


def test_a_step_up_with_no_good_direction_is_money_involved() -> None:
    assert sweep_text.money_tag(_step_up()) == "₹403 Cr involved"
    assert sweep_text.money_tag(_step_up(direction="down")) == "₹403 Cr at risk"
    with figure_style("4"):
        assert sweep_text.money_tag(_step_up()) == "₹403 Cr at risk"


# --- #181 chart labels -----------------------------------------------------------------------


def test_value_axis_fits_its_labels_and_counts_are_whole() -> None:
    import re

    from othor.charts.spec import ChartSpec, Period, Series, Unit
    from othor.charts.svg import TEXT_W, render_svg

    pts = (("2026-05-04", 33830.0), ("2026-06-01", 40904.0), ("2026-07-06", 41543.4))
    spec = ChartSpec(
        id="ahead",
        kind="line",
        title="Leads",
        alt_text="Leads",
        unit=Unit("count", decimals=1),
        period=Period("week", "2026-05-04", "2026-07-06"),
        series=(Series("actual", "Actual", "neutral", pts),),
        provenance={},
    )
    svg = render_svg(spec, (300, 130))
    assert ".4<" not in svg and "41,543" in svg  # no decimals on a count of 100 or more
    for x, label in re.findall(r'<text x="([\d.]+)"[^>]*text-anchor="end"[^>]*>([\d,]+)<', svg):
        assert float(x) - len(label) * 10 * TEXT_W >= 0  # the label starts inside the chart


def test_a_step_chart_names_its_money_unit() -> None:
    from othor.charts.spec import ChartSpec, Period, Series, Unit
    from othor.charts.svg import render_svg
    from othor.core import fmt

    pts = tuple(
        (d, v)
        for d, v in zip(
            ("2026-03-02", "2026-04-06", "2026-05-04", "2026-06-01", "2026-07-06"),
            (3.0, 10.5, 12.0, 20.1, 17.8),
            strict=True,
        )
    )
    spec = ChartSpec(
        id="step",
        kind="step",
        title="Premium",
        alt_text="Premium",
        unit=Unit("currency", "INR", "cr", 1),
        period=Period("week", "2026-03-02", "2026-07-06"),
        series=(Series("v", "Premium", "neutral", pts),),
        provenance={},
    )
    with fmt.money_style("INR"):
        # 0.52: each tick carries the unit ("₹10 Cr"), never a bare "10"
        assert re.search(r">₹[\d.]+ Cr</text>", render_svg(spec, (560, 200)))


# --- #184 the Forecasts page reads the goals the brief tracks ---------------------------------


def test_forecasts_page_shows_a_goal_the_brief_tracks() -> None:
    # Forecasts is an Enterprise Edition page: skipped in the open core alone
    view = pytest.importorskip("othor_ee.forecasts.view")
    goal_cards = view.goal_cards

    spec = copy.deepcopy(SPEC)
    spec["forecast"]["goals"][0]["metric"] = "premium_collected"
    doc = {
        "goals_v2": [{"key": "premium_fy27", "probability": None, "why": "too_wide"}],
        "goals_shown": [
            {
                "key": "premium_fy27",
                "metric": "premium_collected",
                "by": "2027-03-31",
                "target": "26110000000",
                "projection": "21890000000",
                "lower": "7140000000",
                "upper": "36650000000",
                "direction": "at_least",
                "on_track": False,
            }
        ],
    }
    (card,) = goal_cards(spec, doc)
    assert card["state"] == "At risk" and card["chance"] is None
    # 0.47.2 (rules 11): a goal the forecast refuses reads "at today’s pace"
    assert card["line"].startswith("At today’s pace ₹2,189 Cr against the ₹2,611 Cr goal")


def test_a_goal_pace_without_a_full_forecast_says_where_it_comes_from() -> None:
    """#462 (the demo review, owner 21 Dec 2026): the frozen demo's Forecasts said "0 numbers
    forecast" beside a goal's pace. The pace is the same run's simpler forecast (the forecast of
    record) while the number's full forecast is paused; the card and the count say so."""
    view = pytest.importorskip("othor_ee.forecasts.view")

    spec = copy.deepcopy(SPEC)
    spec["forecast"]["goals"][0]["metric"] = "premium_collected"
    doc = {
        "goals_v2": [{"key": "premium_fy27", "probability": None, "why": "definition_changed"}],
        "goals_shown": [
            {
                "key": "premium_fy27",
                "metric": "premium_collected",
                "by": "2027-03-31",
                "target": "26110000000",
                "projection": "21890000000",
                "lower": "7140000000",
                "upper": "36650000000",
                "direction": "at_least",
                "on_track": False,
            }
        ],
    }
    goals = view.goal_cards(spec, doc)
    paused = [{"metric": "premium_collected", "forecast": False}]
    assert view.simpler_notes(spec, goals, paused) == 1
    assert goals[0]["note"].startswith("This pace is from a simpler forecast in the same run; ")
    assert goals[0]["note"].endswith(" has no full forecast right now.")
    assert view.count_words(0, 1) == "No full forecast in this run; goals use a simpler one"
    # with its full forecast shown, no note and the plain count
    goals = view.goal_cards(spec, doc)
    assert view.simpler_notes(spec, goals, [{**paused[0], "forecast": True}]) == 0
    assert "note" not in goals[0]
    assert (
        view.count_words(0) == "0 numbers forecast" and view.count_words(1) == "1 number forecast"
    )
