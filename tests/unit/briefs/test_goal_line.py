# SPDX-License-Identifier: Apache-2.0
"""The goal line (decided 6 Nov 2026): the goal named, no false precision, the real band, red
only when the whole band misses the target, amber when the target is inside the band."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from othor.briefs import rules
from othor.briefs.assemble import goal_lines


@pytest.fixture(autouse=True)
def _rules_10() -> Iterator[None]:
    """These goals carry no likelihood, as a run before 21 Nov stored them: rules 1–10's words
    (rules 11's "at today's pace" is tested at the end)."""
    with rules.brief_rules("10"):
        yield


SPEC = {
    "metrics": {
        "net_revenue": {"name": "Net revenue", "unit": "inr"},
        "dso": {"name": "DSO", "unit": "days"},
    }
}


def _g(**kw):
    base = {
        "key": "fy27_net_revenue",
        "name": "₹60 Cr net revenue in FY27, by 31 Mar",
        "metric": "net_revenue",
        "aggregate": "fiscal_year_total",
        "direction": "at_least",
        "target": "600000000",
        "by": "2027-03-31",
        "projection": "571948559.00",
        "lower": "559000000.00",
        "upper": "585000000.00",
    }
    return {**base, **kw}


def test_the_fiscal_year_goal_line():
    (g,) = goal_lines(SPEC, ["fy27_net_revenue"], [_g()])
    assert g["text"] == (
        "Net revenue FY27 · at today’s pace ₹57.2 Cr against the ₹60 Cr goal "
        "(likely range ₹55.9–58.5 Cr)"
    )
    assert g["tone"] == "off"  # the whole band is under the target
    (amber,) = goal_lines(SPEC, ["fy27_net_revenue"], [_g(upper="612000000.00")])
    assert amber["tone"] == "risk"
    (ok,) = goal_lines(SPEC, ["fy27_net_revenue"], [_g(lower="601000000.00", upper="640000000")])
    assert ok["tone"] == "ok"


def test_a_value_goal_at_most():
    dso = _g(
        key="dso_under_45",
        name="DSO under 45 days by 31 Mar",
        metric="dso",
        aggregate="value",
        direction="at_most",
        target="45",
        projection="41.2",
        lower="38.1",
        upper="44.3",
    )
    (g,) = goal_lines(SPEC, ["dso_under_45"], [dso])
    assert g["text"] == (
        "DSO by 31 Mar · at today’s pace 41 d against the 45 d goal (likely range 38–44 d)"
    )
    assert g["tone"] == "ok"
    assert not goal_lines(SPEC, [], [dso])  # a goal the brief doesn't watch


def test_the_likelihood_sets_the_label_and_the_line_says_it():
    """21 Nov 2026 (indigodemo): the tile, the goal row and What's ahead read one forecast; the
    label comes from its likelihood (80% or more on track, 20% or less off track, else at risk),
    not from whether the band touches the target."""
    dso = _g(
        key="dso_under_45",
        metric="dso",
        aggregate="value",
        direction="at_most",
        target="45",
        projection="43.0",
        lower="34.0",
        upper="52.0",
        probability=61,
    )
    (g,) = goal_lines(SPEC, ["dso_under_45"], [dso])
    assert g["text"] == (
        "DSO by 31 Mar · at today’s pace 43 d against the 45 d goal (likely range 34–52 d) · "
        "61% likely"
    )
    assert g["tone"] == "risk"
    (ok,) = goal_lines(SPEC, ["dso_under_45"], [{**dso, "probability": 80}])
    assert ok["tone"] == "ok"
    (off,) = goal_lines(SPEC, ["dso_under_45"], [{**dso, "probability": 20}])
    assert off["tone"] == "off"


SPEC2 = {
    "metrics": {
        "issue_days": {"name": "Days from login to issue", "unit": "days"},
        "policies": {"name": "Policies issued", "unit": "count"},
    }
}


def test_a_day_target_keeps_its_own_decimals():
    """#147: 'at most 3.5 days' printed '4 d'; a goal figure keeps the target's precision."""
    g = _g(
        key="issue_days",
        metric="issue_days",
        aggregate="value",
        direction="at_most",
        target="3.5",
        projection="3.62",
        lower="3.41",
        upper="3.87",
    )
    (line,) = goal_lines(SPEC2, ["issue_days"], [g])
    assert line["text"] == (
        "Days from login to issue by 31 Mar · at today’s pace 3.6 d against the 3.5 d goal "
        "(likely range 3.4–3.9 d)"
    )


def test_an_at_most_goal_heading_under_its_target_with_a_wide_range_is_at_risk():
    """Fixes 0.42.1 (an insurance pilot's document, 27 Nov 2026): 'at most 3.5 days', heading for
    3.1 days with an 80% range of 1.0–5.1 days. The projection meets the target (`on_track`), but
    the range crosses it, so the goal is At risk (decided 6 Nov; the same with a chance of about
    60%, between 20% and 80%). The direction is not inverted: a range wholly under the target is
    On track, wholly over it Off track. The Business Model page and document say why: where it's
    heading and its range."""
    from othor.web.ontology_view import goal_track

    g = _g(
        key="issue_days",
        metric="issue_days",
        aggregate="value",
        direction="at_most",
        target="3.5",
        projection="3.10",
        lower="1.00",
        upper="5.10",
        on_track=True,
    )
    (line,) = goal_lines(SPEC2, ["issue_days"], [g])
    assert line["tone"] == "risk" and line["on_track"] is True
    # #197 (owner, 29 Nov 2026): heading under the target, range crossing it: amber, but
    # "On course, wide range", not "At risk"
    assert line["wide"] is True
    (short,) = goal_lines(SPEC2, ["issue_days"], [{**g, "projection": "3.90", "on_track": False}])
    assert short["tone"] == "risk" and "wide" not in short  # heading over it: At risk
    (ok,) = goal_lines(SPEC2, ["issue_days"], [{**g, "upper": "3.40"}])
    assert ok["tone"] == "ok"
    (off,) = goal_lines(SPEC2, ["issue_days"], [{**g, "lower": "3.60", "projection": "4.0"}])
    assert off["tone"] == "off"
    assert goal_track("At risk", g, {}, "days", "3.5") == (
        "At risk · at today’s pace 3.1 d against the 3.5 d goal · likely range 1.0–5.1 d"
    )
    # a goal the v2 forecast calls reads as before
    v2 = {"probability": 61, "projection": "3.10"}
    assert goal_track("At risk", g, v2, "days", "3.5") == (
        "At risk · 61% likely · at today’s pace 3.1 d against the 3.5 d goal"
    )


def test_a_count_goal_is_whole():
    """#148: '2,27,200.0 target · tracking 2,09,772.8'; counts are whole in goal lines."""
    g = _g(
        key="policies",
        metric="policies",
        target="227200",
        projection="209772.8",
        lower="205000.4",
        upper="214500.6",
    )
    (line,) = goal_lines(SPEC2, ["policies"], [g])
    assert line["text"] == (
        "Policies issued FY27 · at today’s pace 2,09,773 against the 2,27,200 goal "
        "(likely range 2,05,000–2,14,501)"
    )


def test_goal_figures_by_unit():
    from othor.briefs import values
    from othor.ontology.goal_targets import goal_text

    assert values.rounded("days", "3.62", like="3.5") == "3.6 d"
    assert values.rounded("days", "41.2", like="45") == "41 d"
    assert values.goal_target("days", "3.5") == "3.5 d"
    assert values.goal_target("days", "45.00") == "45 d"
    assert values.rounded("days", "41.2") == "41 d"  # no target named: as before
    assert values.rounded("count", "209772.8", like="227200") == "2,09,773"
    assert values.goal_target("count", "227200.0") == "2,27,200"
    assert values.goal_value("count", "209772.8", like="227200") == "2,09,773"
    assert values.goal_value("inr", "600000000", like="600000000") == values.text("inr", 6e8)
    body = {"metric": "issue_days", "direction": "at_most", "target": "3.5", "by": "2027-03-31"}
    assert goal_text(body, "days", {"issue_days": "Days from login to issue"}) == (
        "Days from login to issue at most 3.5 d by 31 Mar 2027"
    )


def test_a_rupee_rate_goal_keeps_its_paise_and_watch_figures_drop_the_point_zero():
    """#157 (a demo, 26 Nov 2026): a ₹3.10 freight-per-litre goal read '₹3.1 target' in the
    brief and the Weekly Digest; watches read '369.0', '29.0 days'. Money with paise keeps two
    decimals; a whole watch figure has no '.0'. A run sealed before keeps its words (replay)."""
    from othor.briefs import values
    from othor.engine import watches

    spec = {"metrics": {"freight": {"name": "Freight per litre", "unit": "inr_per_metre"}}}
    g = _g(
        key="freight",
        metric="freight",
        aggregate="value",
        direction="at_most",
        target="3.10",
        projection="3.236",
        lower="3.05",
        upper="3.41",
    )
    (line,) = goal_lines(spec, ["freight"], [g])
    assert line["text"] == (
        "Freight per litre by 31 Mar · at today’s pace ₹3.24 against the ₹3.10 goal "
        "(likely range ₹3.05–3.41)"
    )
    assert values.goal_target("inr_per_metre", "42") == "₹42"  # a whole target stays whole
    assert values.indicator_text("369.0", "value") == "369"
    assert values.indicator_text("29.04", "value") == "29"
    assert values.indicator_text("2.5", "value") == "2.5"

    from types import SimpleNamespace

    w = SimpleNamespace(
        indicator={"kind": "value"}, threshold="29.0", direction="above", owner_name="Debashis Sen"
    )
    assert watches.label(w, "days") == "alert above 29 days · Debashis Sen"
    with values.figure_style("1"):  # a run sealed before 0.39.1 replays with its own words
        assert values.goal_target("inr_per_metre", "3.10") == "₹3.1"
        assert values.indicator_text("369.0", "value") == "369.0"


def test_the_wide_range_label_in_the_brief() -> None:
    """#197: the rule and the brief's tag (Forecasts and the Weekly Digest are tested with them)."""
    from jinja2 import Environment, FileSystemLoader

    from othor.briefs.assemble import WIDE, wide_range

    g = {"direction": "at_most", "target": "3.5", "projection": "3.10", "lower": "1.00",
         "upper": "5.10"}  # fmt: skip
    assert wide_range(g) and WIDE == "On course, wide range"
    assert not wide_range({**g, "probability": 61})  # a likelihood decides instead
    assert not wide_range({**g, "projection": "3.9"})
    from othor.briefs.values import goal_tag

    env = Environment(loader=FileSystemLoader("othor/web/templates"), autoescape=True)
    env.globals["goal_tag"] = goal_tag  # as the app's templates have it (#319)
    macro = env.get_template("components/blocks.html").module.goal_line
    assert WIDE in str(macro("x", "risk", True)) and "At risk" in str(macro("x", "risk"))
    assert "On track" in str(macro("x", "ok")) and goal_tag("ok") == "On track"


def test_0472_a_goal_the_forecast_cant_call_is_said_at_todays_pace():
    """The ABG demo run #0329: Forecasts said primary sales was too uncertain to call while the
    goal row tracked ₹225 Cr from the forecast of record. Rules 11 say where that projection
    comes from: the current trend carried on."""
    from othor.briefs.values import figure_style

    with rules.brief_rules("11"), figure_style("8"):  # a run sealed before the one wording
        (g,) = goal_lines(SPEC, ["fy27_net_revenue"], [_g()])
        (called,) = goal_lines(SPEC, ["fy27_net_revenue"], [_g(probability=5)])
    assert g["text"] == (
        "Net revenue FY27 · ₹60 Cr target · at today’s pace ₹57.2 Cr (80% band ₹55.9–58.5 Cr)"
    )
    assert called["text"].startswith("Net revenue FY27 · ₹60 Cr target · tracking ₹57.2 Cr")
