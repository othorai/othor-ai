# SPDX-License-Identifier: Apache-2.0
"""Figure style 12 (0.52 "Typed numbers"): figures shown together are one group of typed values.
A run sealed before replays in its own style (rule 2)."""

from __future__ import annotations

from decimal import Decimal

from othor.briefs import values
from othor.charts.spec import Unit
from othor.engine import sweep_text


def test_whats_ahead_value_and_range_are_one_group():
    """#316: '₹99.1 L expected' beside '₹0.86–1.12 Cr'."""
    v, lo, hi = Decimal("9910000"), Decimal("8600000"), Decimal("11200000")
    assert values.ahead_value("inr", v, among=(v, lo, hi)) == "₹0.99 Cr"
    assert values.ahead_band("inr", lo, hi, among=(v,)) == "₹0.86–1.12 Cr"


def test_whats_ahead_says_a_rate_as_a_percent():
    """#131: First-pass QC '1.0 expected · 0.9 to 1.0' for 97%."""
    v, lo, hi = Decimal("0.97"), Decimal("0.94"), Decimal("0.99")
    assert values.ahead_value("ratio", v, among=(v, lo, hi)) == "97%"
    assert values.ahead_band("ratio", lo, hi, among=(v,)) == "94–99%"
    assert values.ahead_band("percent", lo, hi, among=(v,)) == "94–99%"
    m, a, b = Decimal("2.9"), Decimal("2.2"), Decimal("3.6")
    assert values.ahead_band("ratio", a, b, among=(m,)) == "2.2–3.6×"


def test_a_sealed_run_keeps_its_own_style():
    v, lo, hi = Decimal("9910000"), Decimal("8600000"), Decimal("11200000")
    with values.figure_style("10"):
        assert values.ahead_value("inr", v, among=(v, lo, hi)) == "₹99.1 L"
    with values.figure_style("11"):
        assert values.ahead_band("inr", Decimal("580000"), Decimal("710000")) == "₹5.8–7.1 L"


def _nhg(net: str, fall: str, rise: str) -> dict:
    return {
        "detector": "net_hiding_gross",
        "metric": "net_revenue",
        "fingerprint": "f",
        "slots": {
            "net": net,
            "previous": "2026-09-01",
            "period": "2026-10-01",
            "fall": {"name": "South", "change": fall},
            "rise": {"name": "West", "change": rise},
        },
    }


def test_the_parts_of_a_move_and_their_total_are_one_group():
    """#317 d: the bars read '−₹1.40 Cr / +₹1.21 Cr / −₹0.19 Cr', the words '−₹19 L'."""
    spec = {"metrics": {"net_revenue": {"name": "Net revenue", "unit": "inr"}}}
    f = _nhg("-1900000", "-14000000", "12100000")
    with values.figure_style("13"):
        w = sweep_text._nhg(f, spec)
    assert w["line"].startswith(
        "Net revenue moved −₹0.19 Cr from September to October: South −₹1.40 Cr, West +₹1.21 Cr."
    )
    assert w["title"] == "South fell ₹1.4 Cr; West’s rise hid it"  # a figure on its own
    # figure style 14 (the finding panel review, owner 7 Dec 2026): each figure in its own form,
    # so the total reads −₹19 L on every tab and South as in its title
    with values.figure_style("19"):
        s14 = sweep_text._nhg(f, spec)
    assert s14["line"].startswith(
        "Net revenue moved −₹19 L from September to October: South −₹1.4 Cr, West +₹1.21 Cr."
    )
    # figure style 20 (#440, owner 19 Dec 2026): one group again, as style 12 wrote it
    now = sweep_text._nhg(f, spec)
    assert now["line"].startswith(
        "Net revenue moved −₹0.19 Cr from September to October: South −₹1.40 Cr, West +₹1.21 Cr."
    )
    with values.figure_style("11"):
        old = sweep_text._nhg(f, spec)
    assert old["line"].startswith("Net revenue moved −₹19 L from September to October: South ")


def test_a_pair_from_and_to_is_one_group():
    f = {"slots": {"unit": "percent"}}
    assert sweep_text._units(f, Decimal("0.084"), Decimal("0.14")) == ("8.4%", "14%")
    m = {"slots": {"unit": "inr"}}
    assert sweep_text._units(m, Decimal("9900000"), Decimal("12000000")) == ("₹0.99 Cr", "₹1.20 Cr")
    with values.figure_style("11"):
        assert sweep_text._units(m, Decimal("9900000"), Decimal("12000000"))[0] == "₹99 L"


def test_a_label_on_a_chart_is_in_the_charts_scale():
    cr = Unit("currency", "INR", "cr", 2)
    assert values.in_chart("inr", Decimal("9420000"), cr) == "₹0.94 Cr"
    with values.figure_style("11"):
        assert values.in_chart("inr", Decimal("9420000"), cr) == "₹94.2 L"


def test_a_chart_in_crore_stays_in_crore_in_a_dollar_company():
    """A spec says its own currency: an INR crore chart is never read as millions (0.52 preview,
    a USD company's What's ahead chart read '₹0.46 Cr' for ₹4.62 Cr)."""
    from othor.charts.svg import _labels
    from othor.core import fmt

    cr = Unit("currency", "INR", "cr", 2)
    usd = Unit("currency", "USD", "m", 2)
    with fmt.money_style("USD"):
        assert _labels([4.62], cr) == ["₹4.62 Cr"]
        assert _labels([9.42], usd) == ["$9.42M"]
    assert _labels([4.62], cr) == ["₹4.62 Cr"]


# --- figure style 13 (owner, 7 Dec 2026): a breach's words and its chart in one scale -------------

_RECV = {"metrics": {"recv": {"name": "Receivables over 60 days", "unit": "inr"}}}


def _breach(actual: str, point: str, lower: str, upper: str) -> dict:
    return {
        "detector": "forecast_breach",
        "metric": "recv",
        "fingerprint": "fpb",
        "direction": "up",
        "slots": {
            "grain": "week",
            "period": "2026-08-31",
            "forecast_as_of": "2026-08-30",
            "share": "0.72",
            "actual": actual,
            "point": point,
            "lower": lower,
            "upper": upper,
            "unit": "inr",
        },
    }


def _rows(f: dict, top: float) -> list[tuple[str, float, float, float]]:
    """Eight weeks up to the breach and two after it, one of them at `top` (the chart's largest)."""
    import datetime as dt

    sl = f["slots"]
    at = dt.date.fromisoformat(sl["period"])
    out = []
    for i in range(-7, 3):
        p = (at + dt.timedelta(weeks=i)).isoformat()
        if i == 0:
            out.append((p, float(sl["actual"]), float(sl["lower"]), float(sl["upper"])))
        else:
            out.append((p, top if i == 2 else 5.5e6, 4.5e6, top * 1.05 if i == 2 else 6.4e6))
    return out


def _results(f: dict, top: float) -> list[dict]:
    """The night's forecast breach results on the number: one per row of its chart."""
    return [
        {
            "detector": "forecast_breach",
            "metric": f["metric"],
            "breakdown": "",
            "slots": {
                "grain": "week",
                "period": p,
                "actual": str(a),
                "lower": str(lo),
                "upper": str(hi),
                "unit": "inr",
            },
        }
        for p, a, lo, hi in _rows(f, top)
    ]


def _shown(f: dict, top: float) -> tuple[str, list]:
    """The breach's words as the night writes them (its chart's figures known) and its card and
    full charts."""
    from othor.engine import sweep_charts

    rows = _rows(f, top)
    with sweep_text.chart_tops(sweep_charts.breach_tops(_results(f, top))):
        line = sweep_text._breach(f, _RECV)["line"]
    charts = [sweep_charts.forecast_breach(f, rows, _RECV, card=c) for c in (True, False)]
    return line, charts


def _label(chart) -> str:
    return next(a.label for a in chart.annotations if a.type == "vline")


def test_a_breach_and_its_chart_are_one_group_in_crore_once_one_reaches_a_crore():
    """Owner, 7 Dec 2026: the breach's figures and its chart's are one group; its chart peaks at
    ₹1.07 Cr, so all of it reads in crore: never '₹100 L' on the axis or a '₹102 L' peak."""
    f = _breach("9420000", "5470000", "4510000", "6430000")
    line, charts = _shown(f, 1.02e7)
    assert line == "₹0.94 Cr against the ₹0.55 Cr expected on 30 Aug (likely range ₹0.45–0.64 Cr)."
    for chart in charts:
        assert chart.unit.scale == "cr"
        assert _label(chart) == "31 Aug · ₹0.94 Cr"
    assert charts[1].series[0].points[-3][1] == 0.942


def test_a_breach_and_its_chart_stay_in_lakh_while_all_are_under_a_crore():
    f = _breach("9420000", "5470000", "4510000", "6430000")
    line, charts = _shown(f, 8.0e6)
    assert line == "₹94.2 L against the ₹54.7 L expected on 30 Aug (likely range ₹45.1–64.3 L)."
    for chart in charts:
        assert chart.unit.scale == "l"
        assert _label(chart) == "31 Aug · ₹94.2 L"
    assert charts[1].series[0].points[-3][1] == 94.2


def test_a_breachs_words_and_its_chart_record_one_call_per_figure():
    """CI, 7 Dec 2026: the chart's largest figure came as a float ('11200607.36341' on macOS),
    the words' as the stored six places ('11200607.363410'): the same figure, two spellings, so
    figtrace saw two calls write '₹0.94 Cr' and left it as text on one platform only. The group's
    largest figure is kept at the stored six places, so words and chart are one call."""
    from othor.core import figtrace
    from othor.engine import sweep_charts

    f = _breach("9415179.490000", "5470210.747051", "4510071.481233", "6430350.012870")
    rows = _rows(f, 1.0e7)
    rows[-1] = (rows[-1][0], 1.0e7, 8.0e6, 11200607.36341)  # the chart's largest, as a float
    six = Decimal("0.000001")
    results = _results(f, 1.0e7)
    for r, row in zip(results, rows, strict=True):  # as the night stores them: six places
        for k, v in zip(("actual", "lower", "upper"), row[1:], strict=True):
            r["slots"][k] = str(Decimal(str(v)).quantize(six))
    with figtrace.recording() as rec:
        with sweep_text.chart_tops(sweep_charts.breach_tops(results)):
            line = sweep_text._breach(f, _RECV)["line"]
        sweep_charts.forecast_breach(f, rows, _RECV, card=True)
    assert line == "₹0.94 Cr against the ₹0.55 Cr expected on 30 Aug (likely range ₹0.45–0.64 Cr)."
    for text in ("₹0.94 Cr", "₹0.55 Cr", "₹0.45–0.64 Cr"):
        assert rec.seen[text]["kind"] != "?", text


def test_a_breach_groups_largest_figure_is_kept_at_six_places():
    sl = {"unit": "inr", "actual": "9415179.49", "point": "5470210.747051"}
    sl |= {"lower": "4510071.481233", "upper": "6430350.012870"}
    for top in (11200607.36341, "11200607.363410", Decimal("11200607.3634100")):
        assert str(values.breach_group(sl, top)[-1]) == "11200607.363410"


def test_a_sealed_breach_keeps_its_own_words_and_chart():
    from othor.engine import sweep_charts

    f = _breach("9420000", "5470000", "4510000", "6430000")
    with values.figure_style("12"):
        chart = sweep_charts.forecast_breach(f, _rows(f, 8.0e6), _RECV, card=False)
        assert chart.unit.scale == "l"  # the chart's own values (style 12): lakh
        with sweep_text.chart_tops(sweep_charts.breach_tops(_results(f, 1.02e7))):
            line = sweep_text._breach(f, _RECV)["line"]
    assert line == "₹94.2 L against the ₹54.7 L expected on 30 Aug (likely range ₹45.1–64.3 L)."


def test_a_breachs_words_are_one_group():
    """Words that mixed two scales ('₹1.2 Cr against the ₹80 L expected') read in one."""
    f = _breach("12000000", "8000000", "7000000", "9000000")
    w = sweep_text._breach(f, _RECV)
    assert w["line"] == "₹1.2 Cr against the ₹0.8 Cr expected on 30 Aug (likely range ₹0.7–0.9 Cr)."
    with values.figure_style("12"):
        old = sweep_text._breach(f, _RECV)
    assert old["line"] == "₹1.2 Cr against the ₹80 L expected on 30 Aug (likely range ₹70–90 L)."


def test_a_money_column_is_one_unit():
    """Figure style 14 (the finding panel review, owner 7 Dec 2026): '₹11.2 L' never above
    '₹0.08 Cr'; a value that rounds to nothing in the column's unit reads ₹0."""
    d = [Decimal("1120000"), Decimal("800000"), Decimal("23")]
    assert sweep_text.money_col(d) == ["₹11.2 L", "₹8 L", "₹0"]
    c = [Decimal("-14000000"), Decimal("1200000"), Decimal("-25")]
    assert sweep_text.money_col(c) == ["−₹1.4 Cr", "₹0.12 Cr", "₹0"]
    assert sweep_text.money_col([Decimal("12000"), Decimal("-23")]) == ["₹12,000", "−₹23"]
    with values.figure_style("13"):
        assert sweep_text.money_col(d) == ["₹11.2 L", "₹0.08 Cr", "<₹0.01 Cr"]
