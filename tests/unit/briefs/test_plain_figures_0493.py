# SPDX-License-Identifier: Apache-2.0
"""0.49.3 (the 100-night run of 6 Dec 2026), figure style 11 and Sweep text version 7:

- #294: a figure's all-zero decimals are dropped by the one formatter ("14%", never "14.0%"), and
  two ends that are the same figure are said once ("before, all at 100%", never "100% to 100%");
  a percent axis reads "10% · 15%", never "10.0% · 15.0%";
- #295: a brief tile against its usual range in the usual-range words ("1% below its usual
  range", never "−1% vs band"), two numbers that stop moving together in plain words ("moved
  together less: from closely to hardly at all", never "Correlation fell from 0.75 to −0.26"),
  the same on the finding's chart;
- #316: a What's ahead value, its range and its card in one money unit, the largest's.

A run sealed before (figure style 10) writes as it did, so it replays byte for byte."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

from othor.briefs import ahead, tiles, values
from othor.briefs.values import figure_style
from othor.charts.spec import ChartSpec, Period, Series, Unit
from othor.charts.svg import render_svg
from othor.core import fmt
from othor.engine import finding_charts as fc
from othor.engine import sweep_text
from tests.unit.briefs.test_tiles import RUN, SPEC, _months, _rec
from tests.unit.engine.test_pair_chart_v2 import SPEC as PAIR_SPEC
from tests.unit.engine.test_pair_chart_v2 import _finding, _series

FIX = json.loads(
    (Path(__file__).parents[1] / "engine" / "fixtures" / "findings_1nov.json").read_text()
)
BY = {(f["detector"], f["breakdown_value"]): f for f in FIX["findings"]}


# --- #294: no needless ".0"; one figure at both ends said once --------------------------------


def test_the_one_formatter_drops_all_zero_decimals() -> None:
    assert fmt.trimmed("14.0%") == "14%"
    assert fmt.trimmed("4.00 d") == "4 d"
    assert fmt.trimmed("8.40%") == "8.40%"  # not all zeros: as written
    assert fmt.trimmed("14.5%") == "14.5%"
    assert fmt.trimmed("10.05") == "10.05"
    assert values.said("percent", Decimal("0.14")) == "14%"
    assert values.said("percent", Decimal("0.084")) == "8.4%"
    assert values.said("days", Decimal("4")) == "4 days"
    with figure_style("10"):  # a run sealed before
        assert fmt.trimmed("14.0%") == "14.0%"
        assert values.said("percent", Decimal("0.14")) == "14.0%"


def test_a_step_says_its_figures_without_zero_decimals() -> None:
    f = {**BY[("changepoint", None)]}
    f["slots"] = {**f["slots"], "unit": "percent", "before": "0.084", "after": "0.14"}
    line = sweep_text.words(f, FIX["spec"])["line"]
    assert line.startswith("From 8.4% to 14%, held for ")
    with figure_style("10"):
        assert sweep_text.words(f, FIX["spec"])["line"].startswith("From 8.4% to 14.0%, held")


def test_a_step_with_the_same_figure_at_both_ends_says_it_didnt_change() -> None:
    f = {**BY[("changepoint", None)]}
    f["slots"] = {**f["slots"], "unit": "percent", "before": "1.0", "after": "1.0"}
    line = sweep_text.words(f, FIX["spec"])["line"]
    assert line.startswith("Unchanged at 100%, held for ")
    assert "100% to 100%" not in line


def test_a_middle_80_with_both_ends_alike_says_the_figure_once() -> None:
    """#294 (a quality check, 5 Dec): '…against 100.0% to 100.0% before'."""
    f = {**BY[("rising_variance", "Coimbatore")]}
    f["slots"] = {
        **f["slots"],
        "unit": "percent",
        "p10_recent": "0.71",
        "p10_prior": "1.0",
        "p90_recent": "1.0",
        "p90_prior": "1.0",
    }
    line = sweep_text.words(f, FIX["spec"])["line"]
    assert line == "The middle 80% now runs from 71% to 100%; before, all at 100%."
    with figure_style("10"):
        old = sweep_text.words(f, FIX["spec"])["line"]
    assert old == "The middle 80% now runs from 71.0% to 100.0%, against 100.0% to 100.0% before."


def test_a_range_with_the_same_figure_at_both_ends_is_one_figure() -> None:
    assert values.text_band("inr", 580_000, 580_000) == "₹5.8 L"
    assert values.band("percent", Decimal(1), Decimal(1)) == "100%"
    assert values.band("days", 38, 44) == "38–44 d"
    with figure_style("10"):
        assert values.band("percent", Decimal(1), Decimal(1)) == "100–100%"


def test_a_range_crossing_zero_keeps_both_signed_ends() -> None:
    assert values.band("percent", -0.03, 0.03) == "−3% to 3%"
    assert values.band("count", -12, 12) == "−12 to 12"
    assert values.band("days", -2, 2) == "−2 to 2 d"
    with fmt.money_style("INR"):
        assert values.band("inr", -2.43e7, 2.38e7) == "−₹2.43 Cr to ₹2.38 Cr"
    with figure_style("21"):  # sealed runs keep their original wording
        assert values.band("percent", -0.03, 0.03) == "−3%"


def test_equal_negative_figures_are_said_once() -> None:
    assert values.band("count", -12, -12) == "−12"
    assert values.band("days", -2, -2) == "−2 d"


def test_a_percent_axis_reads_whole_ticks() -> None:
    """#294 (night 087): a chart axis '10.0% / 15.0%'."""
    days = [dt.date(2026, 8, 2) + dt.timedelta(weeks=w) for w in range(8)]
    vals = [0.08, 0.09, 0.084, 0.12, 0.14, 0.15, 0.16, 0.14]
    spec = ChartSpec(
        id="t",
        kind="line",
        title="t",
        unit=Unit("percent", decimals=1),
        period=Period("week", days[0].isoformat(), days[-1].isoformat()),
        series=(
            Series(
                "s",
                "s",
                "neutral",
                tuple((d.isoformat(), v) for d, v in zip(days, vals, strict=True)),
            ),
        ),
        alt_text="t",
    )
    svg = render_svg(spec)
    assert "10%" in svg or "15%" in svg
    assert ".0%" not in svg


# --- #295: plain words on the brief ---------------------------------------------------------


def test_a_tile_against_its_usual_range_says_it_in_plain_words() -> None:
    pts = _months("net_revenue", [45e6] * 11 + [46_200_000])
    below = tiles.tile(
        SPEC, "net_revenue", pts, [_rec("net_revenue", "2026-10-01", 46_728_592, 49e6)], [], RUN
    )
    # brief rules 19 (owner, 20 Dec 2026): with its short words for the brief's line
    assert below["comparison"] == {
        "kind": "band",
        "text": "1% below its usual range",
        "short": "1% below",
    }
    above = tiles.tile(
        SPEC, "net_revenue", pts, [_rec("net_revenue", "2026-10-01", 4e7, 45_700_000)], [], RUN
    )
    assert above["comparison"]["text"] == "1% above its usual range"
    inside = tiles.tile(
        SPEC, "net_revenue", pts, [_rec("net_revenue", "2026-10-01", 4e7, 5e7)], [], RUN
    )
    assert inside["comparison"]["text"] == "within its usual range"
    assert "band" not in ChartSpec.from_json(inside["chart"]).alt_text
    with figure_style("10"):
        old = tiles.tile(
            SPEC, "net_revenue", pts, [_rec("net_revenue", "2026-10-01", 46_728_592, 49e6)], [], RUN
        )
    assert old["comparison"]["text"] == "−1% vs band"


def test_a_steady_tile_still_reads_steady() -> None:
    from othor.briefs import title

    t = {"metric": "dso", "label": "DSO", "comparison": {"text": "within its usual range"}}
    assert title.steady_lead([t]) == "The headline number is within its usual range. "


def test_two_numbers_that_stop_moving_together_say_it_in_plain_words() -> None:
    f = BY[("broken_relationship", None)]
    line = sweep_text.words(f, FIX["spec"])["line"]
    assert "orrelation" not in line
    assert " moved together less: from closely to hardly at all. " in line
    with figure_style("10"):
        assert sweep_text.words(f, FIX["spec"])["line"].startswith("Correlation fell from ")


def test_together_words() -> None:
    assert sweep_text.together("0.81") == "closely"
    assert sweep_text.together("0.5") == "fairly closely"
    assert sweep_text.together("−0.26".replace("−", "-")) == "hardly at all"
    assert sweep_text.together("-0.6") == "the opposite way"
    assert (
        sweep_text.together_less("0.9", "0.75")
        == "moved together less: from closely to less closely"
    )


def test_the_pair_chart_names_no_measure() -> None:
    chart = fc.load(fc.build(_finding("2"), _series(), PAIR_SPEC))
    region = next(a for a in chart.annotations if a.type == "region")
    assert region.label.endswith(" · moved together less")
    assert " r " not in f" {region.label} "
    with figure_style("10"):
        old = fc.build(_finding("2"), _series(), PAIR_SPEC)
    assert " · r 0.81 → 0.02" in old


def test_a_pair_chart_stored_before_shows_todays_words() -> None:
    """An old run's stored chart ("from 7 Sep · r 0.75 → −0.26") is shown in today's words; the
    stored text itself is unchanged."""
    with figure_style("10"):
        stored = fc.build(_finding("1"), _series(), PAIR_SPEC)
    assert "r 0.81 → 0.02" in stored and "correlation fell" in stored
    shown = fc.shown(stored)
    region = next(a for a in shown.annotations if a.type == "region")
    assert region.label.endswith(" · moved together less")
    assert "correlation" not in shown.alt_text
    assert "the two moved together less: from closely to hardly at all." in shown.alt_text


# --- #316: one money unit for a What's ahead figure and its range ---------------------------


def test_whats_ahead_says_a_value_and_its_range_in_one_unit() -> None:
    """Nights 094–095: 'expected ₹99.1 L', range '₹0.86 Cr – ₹1.12 Cr', line '₹0.9–1.1 Cr'."""
    mid, lo, hi = Decimal("9910000"), Decimal("8600000"), Decimal("11200000")
    group = (mid, lo, hi)
    assert ahead._one("inr", mid, among=group) == "₹0.99 Cr"
    assert ahead._band("inr", lo, hi, among=group) == "₹0.86–1.12 Cr"
    card = ahead._card({}, "inr", "Receivables · Mar 2027", mid, lo, hi, None, None, None)
    assert (card["expected"], card["low"], card["high"]) == ("₹0.99 Cr", "₹0.86 Cr", "₹1.12 Cr")
    # a group all under a crore stays in lakh, as each figure alone
    small = (Decimal("640000"), Decimal("580000"), Decimal("710000"))
    assert ahead._band("inr", small[1], small[2], among=small) == "₹5.8–7.1 L"
    assert ahead._one("inr", small[0], among=small) == "₹6.4 L"
    assert ahead._band("inr", Decimal("559e6"), Decimal("585e6")) == "₹55.9–58.5 Cr"
    with figure_style("10"):  # a run sealed before
        assert ahead._one("inr", mid, among=group) == "₹99.1 L"
        assert ahead._band("inr", lo, hi, among=group) == "₹0.9–1.1 Cr"


# --- #319 (formatter part): a figure in a sentence keeps its unit and no '.0' ---------------


def test_a_figure_in_a_sentence_keeps_its_unit() -> None:
    assert values.figure("inr_per_metre", Decimal("52.9"), "said") == "₹52.9 a metre"
    assert values.figure("metres", Decimal("175436"), "said") == "1,75,436 metres"
    assert values.figure("count", Decimal("68"), "said") == "68"
    assert values.figure("count", Decimal("68.4"), "said") == "68.4"
    with figure_style("10"):  # a run sealed before
        assert values.figure("inr_per_metre", Decimal("52.9"), "said") == "52.9"
        assert values.figure("metres", Decimal("175436"), "said") == "1,75,436"
        assert values.figure("count", Decimal("68"), "said") == "68.0"
