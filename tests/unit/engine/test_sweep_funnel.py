# SPDX-License-Identifier: Apache-2.0
"""The Detailed Sweep report's stages (0.61.0): every test of the night stops at one stage, read
from the gate's stored reason; the stages add up to the tests; the funnel only narrows; the
Detectors table's "Today" is the one count by check; the funnel chart and a row's compact chart
come from a ChartSpec."""

from __future__ import annotations

import itertools
from typing import Any

from othor import figures
from othor.charts.spec import Category, ChartSpec
from othor.charts.svg import compact, funnel_step, funnel_widths, render_svg
from othor.engine import sweep_funnel as sf


def _r(
    reason: str | None = None, *, p: str | None = "0.5", passed: bool = False, **kw: Any
) -> dict[str, Any]:
    return {
        "detector": kw.pop("detector", "changepoint"),
        "version": "10",
        "eligible": kw.pop("eligible", True),
        "p_value": p,
        "reason": reason,
        "passed": passed,
        "slots": kw.pop("slots", {}),
        **kw,
    }


NIGHT = [
    _r("no signal"),
    _r("no signal", p="0.2"),
    _r("goal at risk", p="0.001", slots={"kind": "goal"}),
    _r("no signal", p="0.4", slots={"kind": "goal"}),  # a goal test, set aside whatever its p
    _r("below materiality", p="0.001"),
    _r("not significant after FDR (q 0.03)", p="0.004"),
    _r("suppressed by Diwali", p="0.0001"),
    _r("muted", p="0.0001"),
    _r("snoozed until 2026-11-08", p="0.0001"),
    _r("also seen as sales (changepoint)", p="0.0001"),
    _r(None, p="0.00001", passed=True),
    _r(None, p="0.000000001", passed=True),
    _r("fewer than 8 weeks of history", p=None, eligible=False),
    _r("not eligible", p="0.3", eligible=False),
]


def test_each_test_stops_at_one_stage_from_its_stored_reason() -> None:
    parts = sf.split(NIGHT)
    got = {k: len(v) for k, v in parts.items()}
    assert got == {
        "goal": 2,
        "nosig": 2,
        "small": 1,
        "nofdr": 1,
        "left": 3,  # a known pattern, a mute and a snooze
        "same": 1,
        "found": 2,
        "untested": 2,
    }


def test_the_stages_add_up_and_the_funnel_only_narrows() -> None:
    c = sf.counts(sf.split(NIGHT))
    assert c["tested"] == 12 and c["untested"] == 2
    assert sum(c[k] for k in sf.STAGES) == c["tested"]
    assert (c["together"], c["strong"], c["big"], c["held"], c["kept"], c["findings"]) == (
        10,
        8,
        7,
        6,
        3,
        2,
    )
    assert sf.check(c) and sf.check(c, 12)
    assert not sf.check(c, 13)  # not the night's sealed count: the report would be wrong
    broken = {**c, "found": c["found"] + 1}
    assert not sf.check(broken)


def test_a_pool_that_never_reports_is_not_a_test(monkeypatch: Any) -> None:
    """A plug-in's unreported pool (recorded, never a finding) sits with "Couldn't test"."""
    from othor.engine import detect

    assert sf.is_test(_r("no signal"))
    monkeypatch.setattr(detect, "pool_of", lambda r: detect.Pool("quiet", report=False))
    assert not sf.is_test(_r("no signal"))
    assert len(sf.split([_r("no signal")])["untested"]) == 1


def test_today_by_check_is_the_one_count() -> None:
    shown = [
        {"detector": "changepoint", "status": "open"},
        {"detector": "changepoint", "status": "open"},
        {"detector": "concentration", "status": "resolved"},
        {"detector": "net_hiding_gross", "status": "open"},
    ]
    also = [{"detector": "process_artefact"}, {"detector": "lead_lag"}, {"detector": "lead_lag"}]
    got = figures.found_by_check(shown, also)
    assert got["changepoint"] == {"findings": 2, "also": 0}
    assert got["net_hiding_gross"] == {"findings": 1, "also": 0}
    assert got["lead_lag"] == {"findings": 0, "also": 2}
    assert "concentration" not in got  # resolved: nothing today


def test_funnel_widths_are_log_and_never_widen() -> None:
    ws = funnel_widths([362, 360, 34, 21, 18, 14, 9, 4, 3])
    assert ws[0] == 1.0 and all(a >= b for a, b in itertools.pairwise(ws))
    assert 0.2 < ws[-1] < 0.3  # 3 of 362 stays readable on a log scale
    assert funnel_widths([5, 7])[1] == funnel_widths([5, 7])[0]  # a step never wider than above


def _funnel() -> ChartSpec:
    return ChartSpec(
        id="sweep-funnel-1",
        kind="funnel",
        title="How the night's tests narrowed",
        alt_text="All tests 362 → Findings 9",
        categories=(
            Category(key="tests", value=362, role="positive", label="All tests"),
            Category(key="findings", value=9, role="positive", label="Findings"),
        ),
    )


def test_the_funnel_is_a_chart_kind_drawn_by_the_renderer() -> None:
    spec = _funnel()
    svg = render_svg(spec, (600, 120))
    assert svg.startswith("<svg") and svg.count("<polygon") == 2 and ">362<" in svg
    assert render_svg(spec, (600, 120)) == svg  # the same spec, the same bytes
    step = funnel_step(spec, 0)
    assert 'preserveAspectRatio="none"' in step and 'aria-label="All tests: 362"' in step
    assert ">362</text>" in step  # the count beside the step, unstretched
    assert ChartSpec.from_dict(spec.to_dict()) == spec


def test_a_compact_chart_drops_its_axis_titles_only() -> None:
    from othor.charts.spec import Axis, Series, Unit, YAxis

    spec = ChartSpec(
        id="c",
        kind="line",
        title="Sales",
        alt_text="Sales by week",
        unit=Unit(type="currency", code="INR"),
        x=Axis(type="time", label="Week"),
        y=YAxis(label="Sales", caption=True),
        series=(
            Series(
                id="s",
                name="Sales",
                role="positive",
                points=(("2026-10-01", 1.0), ("2026-10-08", 2.0)),
            ),
        ),
    )
    small = compact(spec)
    assert small.x.label is None and small.y.label is None and not small.y.caption
    assert small.series == spec.series
