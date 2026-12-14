# SPDX-License-Identifier: Apache-2.0
"""The charts for the checks that had none (0.41, docs/plans/sweep-charts.md "Built next"),
built when a page or an email is drawn from what the night stored. Each builder takes its values
from the stored results, series and probes, checks itself against the result (a chart that
doesn't agree isn't drawn), and draws through render_svg and render_png."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import numpy as np
import pytest

from othor.charts.png import render_png
from othor.charts.spec import ChartSpec
from othor.charts.svg import render_svg
from othor.engine import sweep_charts as sc
from othor.engine.detectors.base import SeriesIndex
from othor.engine.detectors.distributions import bimodal as bimodal_detector
from othor.engine.detectors.pairs import lead_lag as lead_lag_detector
from othor.engine.store import Point
from tests.detectors.synth import context, noise, points, spec, weeks

W = weeks(20)
SPEC = spec(net_revenue={"name": "Net revenue", "unit": "inr"})


def _breach_results(good: bool = False) -> list[dict]:
    out = []
    for i, w in enumerate(W):
        actual = 9e6 + i * 1e4
        lo, hi = 8.2e6, 1.36e7
        reason = "inside its band"
        sl = {"grain": "week", "period": w.isoformat(), "actual": str(actual), "point": "1.09e7",
              "lower": str(lo), "upper": str(hi), "unit": "inr"}  # fmt: skip
        if i == 14:
            sl["actual"] = "4670000" if not good else "16000000"
            reason = None
            if good:
                sl["good_news"] = True
        if i == 16:
            sl["actual"] = "20000000"
            reason = "suppressed by Diwali week"
        out.append(
            {
                "detector": "forecast_breach",
                "metric": "net_revenue",
                "breakdown": "",
                "slots": sl,
                "reason": reason,
                "direction": "down" if not good else "up",
            }
        )
    return out


def _finding(results: list[dict], i: int = 14) -> dict:
    r = results[i]
    return {**r, "fingerprint": "fp1", "window": [r["slots"]["period"]] * 2}


def _draws(spec_: ChartSpec, size=(620, 190)) -> None:
    assert render_svg(spec_, size).startswith("<svg")
    assert render_png(spec_, size)[:4] == b"\x89PNG"
    assert ChartSpec.from_json(spec_.to_json()) == spec_


def test_forecast_breach_card_ends_at_the_week_outside_its_range():
    rs = _breach_results()
    rows = sc.breach_rows(rs, "net_revenue", "week")
    assert len(rows) == 20 and rows[14] == (W[14].isoformat(), 4670000.0, 8.2e6, 1.36e7)
    card = sc.forecast_breach(_finding(rs), rows, SPEC, card=True)
    pts = card.series[0].points
    assert len(pts) == sc.CARD_PERIODS and pts[-1][0] == W[14].isoformat()
    assert card.unit.scale == "cr" and pts[-1][1] == pytest.approx(0.467)
    assert card.band.lower[-1][1] == pytest.approx(0.82)
    roles = {a.type: a.role for a in card.annotations}
    assert roles == {"point": "negative", "vline": "negative"}
    # figure style 12 (0.52): the label in the chart's own scale, beside its crore axis (#316)
    assert "₹0.47 Cr" in card.annotations[1].label and "Diwali" not in card.to_json()
    _draws(card, sc.CARD)


def test_forecast_breach_page_runs_on_and_names_the_known_week():
    rs = _breach_results()
    rows = sc.breach_rows(rs, "net_revenue", "week")
    known = sc.known_periods(rs, "net_revenue", "week")
    assert known == {W[16].isoformat(): "Diwali week"}
    page = sc.forecast_breach(_finding(rs), rows, SPEC, known=known)
    assert page.series[0].points[-1][0] == W[-1].isoformat()
    grey = [a for a in page.annotations if a.role == "muted"]
    assert [(a.at, a.label) for a in grey] == [(W[16].isoformat(), "Diwali week, known")]
    phone = sc.forecast_breach(_finding(rs), rows, SPEC, known=known, phone=True)
    assert [a.label for a in phone.annotations if a.role == "muted"] == [None]
    _draws(page)
    _draws(phone, sc.PHONE)


def test_forecast_breach_colour_follows_the_good_direction():
    rs = _breach_results(good=True)
    rows = sc.breach_rows(rs, "net_revenue", "week")
    card = sc.forecast_breach(_finding(rs), rows, SPEC, card=True)
    assert {a.role for a in card.annotations} == {"good"}
    assert sc.breach_role({"watch": True}) == "neutral"
    assert sc.breach_role({}) == "negative"
    assert "#1B8A4A" in render_svg(card, sc.CARD)  # green, the ok token


def test_forecast_breach_has_no_chart_for_a_goal_or_a_missing_week():
    rs = _breach_results()
    rows = sc.breach_rows(rs, "net_revenue", "week")
    assert sc.forecast_breach({**_finding(rs), "slots": {"kind": "goal"}}, rows, SPEC) is None
    assert sc.forecast_breach(_finding(rs), rows[:10], SPEC) is None


def test_the_brief_reads_the_same_rows_from_the_forecasts_of_record():
    rs = _breach_results()
    record = [
        {
            "metric": "net_revenue",
            "grain": "week",
            "period": r["slots"]["period"],
            "lower": r["slots"]["lower"],
            "upper": r["slots"]["upper"],
            "point": "1",
        }
        for r in rs
    ]
    pts = [
        Point(
            "net_revenue",
            "week",
            "",
            None,
            dt.date.fromisoformat(r["slots"]["period"]),
            Decimal(r["slots"]["actual"]),
        )
        for r in rs
    ]
    assert sc.breach_rows_from_record(record, pts, "net_revenue", "week") == sc.breach_rows(
        rs, "net_revenue", "week"
    )


# --- lead/lag ---------------------------------------------------------------------------------

LW = weeks(80)


def _lead_lag():
    lead = 100 + noise(4, 80, 10)
    follow = np.roll(lead, 4) * 3000 + noise(5, 80, 2) * 3000
    sp = spec(
        deals_won={"name": "Deals won", "kind": "flow", "unit": "count", "agg": "sum"},
        invoiced_value={"name": "Invoiced value", "kind": "flow", "unit": "inr", "agg": "sum"},
    )
    sp["pairs"] = [{"key": "dw", "a": "deals_won", "b": "invoiced_value", "relation": "leads"}]
    pts = points("deals_won", "week", LW, lead) + points("invoiced_value", "week", LW, follow)
    (r,), _ = lead_lag_detector(context(sp, pts))
    return r.as_json(), SeriesIndex(pts), sp


def test_lead_lag_draws_the_two_lines_and_the_lead_bars_from_its_own_measure():
    r, series, sp = _lead_lag()
    lines, bars = sc.lead_lag(r, series, sp)
    lag = r["slots"]["lag_weeks"]
    assert lag == 4
    follower, leader = lines.series
    assert follower.scale == leader.scale == "own" and leader.shift == 4 and follower.shift == 0
    assert leader.name == "deals won, moved on 4 weeks" and leader.role == "positive"
    assert len(follower.points) == sc.LINE_WEEKS
    assert [c.key for c in bars.categories] == [str(k) for k in range(1, 9)]
    chosen = next(c for c in bars.categories if c.key == "4")
    assert chosen.label == "strongest" and chosen.role == "positive"
    assert chosen.value == pytest.approx(float(r["slots"]["r"]), abs=1e-3)
    assert all(c.role == "muted" for c in bars.categories if c.key != "4")
    assert bars.annotations == ()  # no later check for lead/lag yet: no ring
    _draws(lines)
    _draws(bars, sc.BARS)


def test_a_lead_lag_chart_that_disagrees_with_its_result_is_not_drawn():
    r, series, sp = _lead_lag()
    r["slots"]["r"] = "0.1"
    assert sc.lead_lag(r, series, sp) is None


# --- bimodal and process artefact --------------------------------------------------------------


def _bimodal():
    g = np.random.default_rng(1)
    v = np.concatenate(
        [g.lognormal(np.log(45_000), 0.3, 1100), g.lognormal(np.log(270_000), 0.3, 900)]
    )
    v = np.round(v, 2)
    dist = {"key": "aov", "metric": "order_value", "values": [str(x) for x in v]}
    (r,), _ = bimodal_detector(context(spec(), [], {"distributions": [dist]}))
    sp = spec(order_value={"name": "Order value", "unit": "inr"})
    return r.as_json(), {"sales": {"distributions": [{"key": "aov", "values": dist["values"]}]}}, sp


def test_bimodal_marks_the_two_typical_values_and_the_average():
    r, probes, sp = _bimodal()
    chart, near = sc.bimodal(r, probes, sp)
    labels = [a.label for a in chart.annotations]
    assert [lab.split(" ")[0] for lab in labels] == ["typical", "average", "typical"]
    assert [a.role for a in chart.annotations] == ["positive", "negative", "positive"]
    assert all(0 <= a.value < 1 for a in chart.annotations)
    assert sum(c.value for c in chart.categories) <= len(
        probes["sales"]["distributions"][0]["values"]
    )
    assert 0 <= near < 0.2
    _draws(chart, (620, 200))


def test_bimodal_with_other_values_than_the_check_read_has_no_chart():
    r, probes, sp = _bimodal()
    probes["sales"]["distributions"][0]["values"] = probes["sales"]["distributions"][0]["values"][
        1:
    ]
    assert sc.bimodal(r, probes, sp) is None


ART = {
    "detector": "process_artefact",
    "series": ["threshold|approval_limit"],
    "metric": "approval_limit",
    "slots": {
        "limit": "500000",
        "band": "50000",
        "below": 21,
        "above": 1,
        "events": 288,
        "label": "discount approval limit",
    },
}
BINS = {
    "erp": {
        "bins": [
            {
                "key": "approval_limit",
                "band": "50000",
                "from": "100000",
                "counts": [30, 28, 25, 22, 18, 14, 12, 21, 1, 3, 2, 2, 1, 0],
            }
        ]
    }
}


def test_artefact_draws_the_bands_with_the_one_under_the_limit_red():
    chart = sc.artefact(ART, BINS, SPEC)
    cats = chart.categories
    assert len(cats) == 14 and cats[0].key == "₹1 L"
    assert (cats[7].role, cats[7].label, cats[8].role, cats[8].label) == (
        "negative", "21", "neutral", "1",
    )  # fmt: skip
    assert {c.role for i, c in enumerate(cats) if i not in (7, 8)} == {"muted"}
    (v,) = chart.annotations
    assert (v.type, v.at, v.value, v.role) == ("vline", cats[8].key, 0.0, "negative")
    assert v.label == "₹5 L discount approval limit"
    _draws(chart, sc.CARD)
    _draws(chart, sc.PHONE)


def test_artefact_without_bins_or_with_other_counts_has_no_chart():
    assert sc.artefact(ART, {}, SPEC) is None  # a night before the bins probe
    other = {"erp": {"bins": [{**BINS["erp"]["bins"][0], "counts": [0] * 14}]}}
    assert sc.artefact(ART, other, SPEC) is None


def test_also_found_lists_what_passed_with_no_money_and_nothing_else():
    r, probes, sp = _bimodal()
    sp["detectors"]["fdr_q"] = "0.01"
    passed = {**r, "reason": "below materiality", "q_value": "0.000100000000"}
    weak = {**r, "reason": "below materiality", "q_value": "0.200000000000"}
    other = {**r, "detector": "changepoint", "reason": "below materiality", "q_value": "0.0001"}
    art = {**ART, "reason": "below materiality", "q_value": "0.001"}
    got = sc.also_found([passed, weak, other, art], sp, None, {**probes, **BINS})
    assert [g["detector"] for g in got] == ["process_artefact", "bimodal_average"]
    assert got[0]["title"] == "21 landed just under the ₹5 L discount approval limit"
    assert "95%" in got[0]["line"] and len(got[0]["charts"]) == 1
    assert got[1]["title"].startswith("Order value falls into two groups: a typical ₹")
    assert len(got[1]["charts"]) == 1
