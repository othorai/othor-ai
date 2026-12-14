# SPDX-License-Identifier: Apache-2.0
"""Chart specs for the /_components pages and the golden chart tests.

The headline values are the Indigo Thread sample company's (run of 1 Nov 2026): monthly net
revenue, P1 contributions (−1.40 / +1.21 / −0.19), P2 step (9% → 14% on 14 Aug), P3 shares
(48% → 62%), P7 quantiles (p10 1.6, p90 7.9). Weekly shapes and bands are illustrative
stand-ins until the engine computes them (M5–M7). In the product, every spec is built by the
engine from computed results; nothing here is shown outside /_components and chart tests.
"""

from __future__ import annotations

from othor.briefs import values
from othor.charts.spec import (
    Annotation,
    Axis,
    Band,
    Category,
    ChartSpec,
    Period,
    Role,
    Series,
    Unit,
    YAxis,
)
from othor.core.numbers import N

CR = Unit(type="currency", code="INR", scale="cr", decimals=2)
PCT = Unit(type="percent", decimals=0)


def _weeks(start: str, values: list[float]) -> tuple[tuple[str, float], ...]:
    import datetime as dt

    d0 = dt.date.fromisoformat(start)
    return tuple(((d0 + dt.timedelta(weeks=i)).isoformat(), v) for i, v in enumerate(values))


def demo_specs() -> dict[str, ChartSpec]:
    tile_dates = [
        "2026-05-31",
        "2026-06-30",
        "2026-07-31",
        "2026-08-31",
        "2026-09-30",
        "2026-10-31",
    ]
    rev = [4.75, 4.90, 4.75, 4.46, 4.81, 4.62]
    specs = {
        "sparkline_below": ChartSpec(
            id="demo:tile:net-revenue",
            kind="sparkline",
            title="Net revenue · monthly",
            unit=CR,
            period=Period("month", "2026-05-01", "2026-10-31"),
            series=(
                Series("rev", "Net revenue", "negative", tuple(zip(tile_dates, rev, strict=True))),
            ),
            band=Band(
                "rev",
                0.8,
                tuple(zip(tile_dates, [4.6, 4.7, 4.75, 4.65, 4.85, 4.9], strict=True)),
                tuple(zip(tile_dates, [5.0, 5.1, 5.15, 5.05, 5.25, 5.3], strict=True)),
            ),
            alt_text="Net revenue, monthly, May–Oct 2026: ₹4.62 Cr in October, below its likely range.",
        ),
        "sparkline_neutral": ChartSpec(
            id="demo:tile:cash",
            kind="sparkline",
            title="Cash · monthly",
            unit=CR,
            series=(
                Series(
                    "cash",
                    "Cash",
                    "neutral",
                    tuple(zip(tile_dates, [1.6, 1.9, 1.7, 2.0, 2.2, 2.1], strict=True)),
                ),
            ),
            alt_text="Cash, monthly, May–Oct 2026: ₹2.10 Cr at the end of October.",
        ),
        "sparkline_on_track": ChartSpec(
            id="demo:tile:dso",
            kind="sparkline",
            title="DSO · monthly",
            unit=Unit("days", decimals=0),
            series=(
                Series(
                    "dso",
                    "DSO",
                    "positive",
                    tuple(zip(tile_dates, [52, 51, 50, 49, 47, 46], strict=True)),
                ),
            ),
            alt_text="DSO, monthly, May–Oct 2026: 46 days in October, on track for 45.",
        ),
        "bars_contribution": ChartSpec(
            id="demo:p1:net-gross",
            kind="bars_contribution",
            title="Net revenue change by region · Oct vs Sep",
            unit=CR,
            x=Axis("category"),
            categories=(
                Category("South", -1.40, "negative"),
                Category("West", 1.21, "positive"),
                Category("Total", -0.19, "neutral", total=True),
            ),
            alt_text="Net revenue change, October vs September 2026: South −₹1.40 Cr, West +₹1.21 Cr, total −₹0.19 Cr.",
        ),
        "step": ChartSpec(
            id="demo:p2:receivables-60",
            kind="step",
            title="Receivables over 60 days · share, weekly",
            unit=PCT,
            period=Period("week", "2026-06-05", "2026-10-30"),
            y=YAxis("%", zero_based=True),
            series=(
                Series(
                    "over60",
                    "Over 60 days",
                    "negative",
                    _weeks("2026-06-05", [0.09] * 10 + [0.14] * 12),
                ),
            ),
            annotations=(
                Annotation(
                    "vline", at="2026-08-14", label="14 Aug", role="negative", style="dashed"
                ),
            ),
            alt_text="Receivables over 60 days, weekly share, Jun–Oct 2026: stepped from 9% to 14% on 14 Aug and stayed there.",
        ),
        "bars_share": ChartSpec(
            id="demo:p3:order-book",
            kind="bars_share",
            title="Top 4 customers' share of the order book",
            unit=PCT,
            x=Axis("category"),
            categories=(
                Category("Today", 0.62, "neutral", label="Top 4 · 62%"),
                Category("June", 0.48, "muted", label="48%"),
            ),
            alt_text="Top 4 customers' share of the order book: 62% today, 48% in June.",
        ),
        "gap_block": ChartSpec(
            id="demo:p4:ravira",
            kind="gap_block",
            title="Ravira Exports · invoices, weekly",
            unit=CR,
            period=Period("week", "2026-08-03", "2026-11-01"),
            series=(
                Series(
                    "inv",
                    "Invoices",
                    "neutral",
                    _weeks(
                        "2026-08-03", [0.13, 0.11, 0.14, 0.12, 0.12, 0.10, 0.14, 0.13, 0.12, 0.11]
                    ),
                ),
            ),
            annotations=(
                Annotation(
                    "region",
                    from_="2026-10-12",
                    to="2026-11-01",
                    label="no invoices",
                    style="dashed",
                ),
            ),
            alt_text="Ravira Exports, weekly invoices Aug–Oct 2026: none since 9 Oct.",
        ),
        "line_spread": ChartSpec(
            id="demo:p7:dispatch-spread",
            kind="line",
            title="Dispatch time, Coimbatore · days",
            unit=Unit("days", decimals=1),
            period=Period("week", "2026-08-01", "2026-10-31"),
            series=(
                Series(
                    "avg",
                    "average 4.1 d",
                    "neutral",
                    _weeks(
                        "2026-08-01",
                        [4.1, 4.0, 4.1, 4.2, 4.1, 4.1, 4.0, 4.1, 4.2, 4.1, 4.0, 4.1, 4.1, 4.1],
                    ),
                ),
            ),
            band=Band(
                "avg",
                0.8,
                _weeks("2026-08-01", [3.1] * 6 + [2.6, 2.2, 1.9, 1.7, 1.6, 1.6, 1.6, 1.6]),
                _weeks("2026-08-01", [5.1] * 6 + [5.9, 6.6, 7.2, 7.6, 7.9, 7.9, 7.9, 7.9]),
                source="p10-p90",
                role="negative",
                label="middle 80%",
            ),
            annotations=(
                Annotation(
                    "vline",
                    at="2026-09-12",
                    label="12 Sep · spread starts widening",
                    role="negative",
                    style="dashed",
                ),
            ),
            alt_text="Coimbatore dispatch time Aug–Oct 2026: average held at 4.1 days while the spread from the lowest to the highest tenth widened from 12 Sep.",
        ),
        "line_decoupling": ChartSpec(
            id="demo:p6:freight",
            kind="line",
            title="Freight per metre and metres dispatched · index",
            unit=Unit("ratio", decimals=0),
            period=Period("week", "2026-08-01", "2026-10-31"),
            series=(
                Series(
                    "metres",
                    "metres dispatched",
                    "neutral",
                    _weeks(
                        "2026-08-01",
                        [100, 103, 99, 101, 104, 100, 102, 101, 99, 100, 101, 100, 102],
                    ),
                ),
                Series(
                    "fpm",
                    "freight per metre +19%",
                    "negative",
                    _weeks(
                        "2026-08-01",
                        [100, 102, 99, 100, 103, 100, 108, 113, 116, 118, 119, 118, 119],
                    ),
                ),
            ),
            annotations=(
                Annotation(
                    "region",
                    from_="2026-09-08",
                    to="2026-10-31",
                    label="from 8 Sep · moved together less",
                ),
            ),
            alt_text="Freight per metre rose 19% from 8 Sep 2026 while metres dispatched stayed level; the two moved together less: from closely to hardly at all.",
        ),
        "line_forecast": ChartSpec(
            id="demo:p1:forecast",
            kind="line",
            title="Net revenue against its likely range · weekly",
            unit=CR,
            period=Period("week", "2026-08-08", "2026-10-31"),
            series=(
                Series(
                    "rev",
                    "Net revenue",
                    "neutral",
                    _weeks(
                        "2026-08-08",
                        [1.10, 1.14, 1.08, 1.31, 1.05, 1.09, 1.12, 1.15, 1.18, 1.10, 1.21, 0.96],
                    ),
                ),
            ),
            band=Band(
                "rev",
                0.8,
                _weeks(
                    "2026-08-08",
                    [1.02, 1.04, 1.03, 1.06, 1.05, 1.05, 1.06, 1.07, 1.08, 1.08, 1.09, 1.10],
                ),
                _weeks(
                    "2026-08-08",
                    [1.22, 1.24, 1.23, 1.27, 1.25, 1.25, 1.27, 1.28, 1.29, 1.29, 1.31, 1.32],
                ),
            ),
            annotations=(Annotation("point", at="2026-10-24", value=0.96, role="negative"),),
            alt_text="Weekly net revenue Jun–Oct 2026 against its likely range: the last week is below it.",
        ),
        **_dashboard_demos(),
        **_sweep_041_demos(),
    }
    return specs


def _sweep_041_demos() -> dict[str, ChartSpec]:
    """0.41 (docs/plans/sweep-charts.md): the pieces the checks without a chart use: upright
    columns (lead bars with a ring, a pile-up under a limit, the weeks to watch), two lines on
    their own scales with one moved on by its lead, and a move the good way in green."""
    lead = [0.21, 0.34, 0.52, 0.78, 0.41, 0.18, 0.05, -0.08, -0.12, 0.02, 0.09, 0.11]
    revenue = [1.10, 1.14, 1.08, 1.21, 1.05, 1.09, 1.12, 1.15, 1.18, 1.10, 1.21, 1.26]
    euro = [89.1, 89.6, 89.3, 90.4, 90.1, 90.6, 91.2, 90.8, 91.6, 92.0, 91.7, 92.9]
    moves = [0.4, -0.3, 1.1, -0.6, 0.2, 0.7, -0.4, 0.9, -0.2, 0.3, -0.5, 2.6]
    bands = [30, 28, 25, 22, 18, 14, 12, 21, 1, 3, 2, 2, 1, 0]
    return {
        "columns_lead": ChartSpec(
            id="demo:columns:lead",
            kind="columns",
            title="How closely net revenue follows the euro, by weeks apart",
            unit=Unit("ratio", decimals=2),
            x=Axis("category", label="weeks the euro comes first"),
            y=YAxis(zero_line=True),
            categories=tuple(
                Category(
                    str(i + 1),
                    v,
                    "positive" if i == 3 else "muted",
                    label="strongest" if i == 3 else None,
                )
                for i, v in enumerate(lead)
            ),
            annotations=(Annotation("point", at="4", role="neutral"),),
            alt_text="Net revenue follows the euro most closely 4 weeks later; the later check "
            "agrees.",
        ),
        "columns_limit": ChartSpec(
            id="demo:columns:limit",
            kind="columns",
            title="Discount approvals · how many in each ₹50,000 band",
            unit=Unit("count"),
            x=Axis("category", label="amount, each bar a ₹50,000 band"),
            categories=tuple(
                Category(
                    N.show(N.money((2 + i) * 50_000), scale="auto"),
                    float(n),
                    "negative" if i == 7 else "neutral" if i == 8 else "muted",
                    label=str(n) if i in (7, 8) else None,
                )
                for i, n in enumerate(bands)
            ),
            annotations=(
                Annotation(
                    "vline", at="₹5 L", value=0.0, label="₹5 L approval limit", role="negative"
                ),
            ),
            alt_text="21 approvals in the ₹50,000 under the ₹5 L limit, 1 in the ₹50,000 over it.",
        ),
        "columns_watch": ChartSpec(
            id="demo:columns:watch",
            kind="columns",
            title="The euro's weekly moves, and the week to watch",
            unit=Unit("percent", decimals=1),
            x=Axis("category", label="the euro, week by week · then the weeks ahead"),
            y=YAxis(zero_line=True),
            categories=(
                *(
                    Category(
                        f"w{i + 1}",
                        v / 100,
                        "positive" if i == 11 else "muted",
                        label="+2.6%" if i == 11 else None,
                    )
                    for i, v in enumerate(moves)
                ),
                *(Category(f"a{i + 1}", 0.0, "muted") for i in range(3)),
            ),
            annotations=(
                Annotation("region", from_="a1", to="a3"),
                Annotation(
                    "vline",
                    at="a3",
                    value=0.5,
                    label="watch net revenue · week of 16 Nov",
                    role="neutral",
                ),
            ),
            alt_text="The euro rose 2.6% in its latest week; watch net revenue in the week of "
            "16 Nov.",
        ),
        "line_two_scales": ChartSpec(
            id="demo:line:two-scales",
            kind="line",
            title="Net revenue, and the euro 3 weeks earlier · weekly",
            unit=CR,
            period=Period("week", "2026-08-08", "2026-10-24"),
            series=(
                Series(
                    "c",
                    "net revenue",
                    "neutral",
                    _weeks("2026-08-08", revenue),
                    scale="own",
                    unit=CR,
                ),
                Series(
                    "o",
                    "euro, moved on 3 weeks",
                    "positive",
                    _weeks("2026-07-18", euro),
                    scale="own",
                    unit=Unit("ratio", decimals=2),
                    shift=3,
                ),
            ),
            alt_text="Net revenue by week, and the euro drawn 3 weeks later than it happened; "
            "each line on its own scale.",
        ),
        "line_breach_good": ChartSpec(
            id="demo:line:breach-good",
            kind="line",
            title="Net revenue · weekly, with the range expected before each week",
            unit=CR,
            period=Period("week", "2026-08-08", "2026-10-24"),
            series=(
                Series("a", "net revenue", "neutral", _weeks("2026-08-08", [*revenue[:11], 1.42])),
            ),
            band=Band(
                "a",
                0.8,
                _weeks("2026-08-08", [1.02 + 0.006 * i for i in range(12)]),
                _weeks("2026-08-08", [1.22 + 0.009 * i for i in range(12)]),
                role="muted",
                label=None,  # the marked week is the last: the band is unnamed (0.41)
            ),
            annotations=(
                Annotation("point", at="2026-10-24", value=1.42, role="good"),
                Annotation(
                    "vline", at="2026-10-24", label="24 Oct · ₹1.42 Cr", role="good", style="dashed"
                ),
            ),
            alt_text="Net revenue in the week of 24 Oct came in at ₹1.42 Cr, above its expected "
            "range, the way it should go.",
        ),
        "sparkline_outside": ChartSpec(
            id="demo:sparkline:outside",
            kind="sparkline",
            title="Net revenue, with the euro moved on 3 weeks",
            unit=CR,
            period=Period("week", "2026-08-08", "2026-10-24"),
            series=(
                Series("c", "net revenue", "neutral", _weeks("2026-08-08", revenue)),
                Series("o", "euro", "muted", _weeks("2026-07-18", euro), scale="own", shift=3),
            ),
            alt_text="Net revenue, the last 12 weeks, with the euro 3 weeks earlier behind it.",
        ),
    }


MONTH_ENDS = (
    "2025-11-30",
    "2025-12-31",
    "2026-01-31",
    "2026-02-28",
    "2026-03-31",
    "2026-04-30",
    "2026-05-31",
    "2026-06-30",
    "2026-07-31",
    "2026-08-31",
    "2026-09-30",
    "2026-10-31",
)


def _dashboard_demos() -> dict[str, ChartSpec]:
    """0.29 (Discover 2.0): the dashboard's new chart kinds, with illustrative values."""
    ages = [
        [62, 60, 61, 63, 59, 58, 57, 58, 56, 55, 53, 49],
        [20, 21, 20, 19, 21, 22, 22, 21, 22, 22, 22, 22],
        [11, 12, 12, 11, 12, 12, 13, 13, 14, 14, 15, 17],
        [7, 7, 7, 7, 8, 8, 8, 8, 8, 9, 10, 12],
    ]
    bands: tuple[tuple[str, Role], ...] = (("0–30 days", "positive"), ("31–60 days", "positive"))
    bands += (("61–90 days", "negative"), ("Over 90 days", "negative"))
    weeks = _weeks("2026-08-10", [0.0] * 12)
    days = ("Mon", "Tue", "Wed", "Thu", "Fri")
    base = (0.45, 0.5, 0.55, 0.6, 0.95)
    heat = tuple(
        Series(
            d.lower(),
            d,
            "positive",
            tuple(
                (w, round(base[i] * (1.7 if j == 11 else 1.4 if j == 5 else 1.0), 2))
                for j, (w, _) in enumerate(weeks)
            ),
        )
        for i, d in enumerate(days)
    )
    actual = [3.6, 3.9, 4.2, 3.8, 4.6, 3.9, 4.0, 4.2, 4.3, 4.2, 4.18, 4.1]
    ahead = ("2026-10-31", "2026-11-30", "2026-12-31", "2027-01-31")
    return {
        "stacked_share": ChartSpec(
            id="demo:ageing",
            kind="stacked_share",
            title="Receivables by age",
            unit=PCT,
            period=Period("month", MONTH_ENDS[0], MONTH_ENDS[-1]),
            series=tuple(
                Series(
                    f"age{k}",
                    name,
                    role,
                    tuple(zip(MONTH_ENDS, [v / 100 for v in row], strict=True)),
                )
                for k, ((name, role), row) in enumerate(zip(bands, ages, strict=True))
            ),
            annotations=(Annotation("point", at=MONTH_ENDS[-1], label="29%", role="negative"),),
            alt_text="Share of the amount owed by age, each month end: over 60 days grows from 18% to 29%.",
        ),
        "heatmap": ChartSpec(
            id="demo:weekday",
            kind="heatmap",
            title="When money comes in",
            unit=CR,
            period=Period("week", weeks[0][0], weeks[-1][0]),
            series=heat,
            alt_text="Bank credits by weekday over 12 weeks: Fridays bring the most.",
        ),
        "bullet": ChartSpec(
            id="demo:goal",
            kind="bullet",
            title="DSO at most 45 days by 31 Mar",
            unit=Unit(type="days"),
            categories=(
                Category("low", 41, "muted", label="41 d"),
                Category("high", 47, "muted", label="47 d"),
                Category("expected", 44, "neutral", label="44"),
                Category("bad_above", 1, "muted"),
            ),
            annotations=(Annotation("threshold", value=45, label="goal 45", role="negative"),),
            alt_text="DSO heading for 44 days by 31 March, likely between 41 and 47; the goal is at most 45.",
        ),
        "small_multiples": ChartSpec(
            id="demo:dso_by",
            kind="small_multiples",
            title="Days to pay by region",
            unit=Unit(type="days"),
            period=Period("month", MONTH_ENDS[0], MONTH_ENDS[-1]),
            series=(
                Series(
                    "s",
                    "West",
                    "muted",
                    tuple(
                        zip(
                            MONTH_ENDS,
                            [38, 39, 38, 39, 40, 39, 39, 40, 39, 40, 41, 42],
                            strict=True,
                        )
                    ),
                ),
                Series(
                    "c",
                    "South",
                    "negative",
                    tuple(
                        zip(
                            MONTH_ENDS,
                            [42, 43, 41, 42, 44, 43, 42, 43, 42, 43, 46, 51],
                            strict=True,
                        )
                    ),
                    emphasis=True,
                ),
                Series(
                    "e",
                    "Export",
                    "muted",
                    tuple(
                        zip(
                            MONTH_ENDS,
                            [44, 45, 44, 45, 46, 45, 44, 45, 46, 45, 46, 47],
                            strict=True,
                        )
                    ),
                ),
            ),
            alt_text="Days to pay by region over 12 months on one scale: South rose to 51 days.",
        ),
        "line_ahead": ChartSpec(
            id="demo:ahead",
            kind="line",
            title="Collections, last 12 months and what's ahead",
            unit=CR,
            period=Period("month", MONTH_ENDS[0], ahead[-1]),
            series=(
                Series("actual", "Actual", "positive", tuple(zip(MONTH_ENDS, actual, strict=True))),
                Series(
                    "expected",
                    "Expected",
                    "positive",
                    tuple(zip(ahead, [4.1, 4.05, 4.25, 4.6], strict=True)),
                    style="dotted",
                ),
            ),
            band=Band(
                "expected",
                0.8,
                tuple(zip(ahead, [4.1, 3.7, 3.8, 4.1], strict=True)),
                tuple(zip(ahead, [4.1, 4.4, 4.7, 5.1], strict=True)),
                role="positive",
            ),
            annotations=(
                Annotation("threshold", value=4.5, label="Goal 4.5"),
                Annotation("vline", at="2026-10-31", label="ahead", role="muted", style="dashed"),
            ),
            alt_text="Monthly collections over the last 12 months and the expected range for the next three, against a goal of ₹4.5 Cr.",
        ),
        # Forecasts 1.0 (F3): today, the likely range to where it can see, the wider range past
        # it (lighter), and the assumption zone to the year end
        "line_horizon": ChartSpec(
            id="demo:horizon",
            kind="line",
            title="Collections, actual and ahead",
            unit=CR,
            period=Period("month", MONTH_ENDS[0], "2027-03-31"),
            series=(
                Series("actual", "Actual", "neutral", tuple(zip(MONTH_ENDS, actual, strict=True))),
                Series(
                    "expected",
                    "Expected",
                    "muted",
                    tuple(zip(ahead, [4.1, 4.05, 4.25, 4.3], strict=True)),
                    style="dotted",
                ),
            ),
            band=Band(
                "expected",
                0.8,
                tuple(zip(ahead, [4.1, 3.8, 3.4, 2.9], strict=True)),
                tuple(zip(ahead, [4.1, 4.3, 5.1, 5.7], strict=True)),
                role="positive",
            ),
            annotations=(
                Annotation("vline", at="2026-10-31", label="today", role="neutral", style="solid"),
                Annotation(
                    "horizon", at="2026-11-30", to="2027-03-31", label="can see to here · Nov"
                ),
                Annotation("region", from_="2027-01-31", to="2027-03-31", label="Assumption"),
            ),
            alt_text="Monthly collections over the last 12 months, the likely range to November, a wider range to January, then an assumption to March.",
        ),
        # Summary 1.1: a line that explains itself, its turning point dated, its high and low
        "line_marks": ChartSpec(
            id="demo:summary:marks",
            kind="line",
            title="Receivables over 60 days · 1 Quarter",
            unit=Unit(type="currency", code="INR", scale="l", decimals=1),
            period=Period("week", "2026-07-27", "2026-10-19"),
            series=(Series("now", "1 Quarter", "positive", _weeks("2026-07-27", R60), "smooth"),),
            annotations=(
                Annotation("vline", at="2026-08-10", label="10 Aug", role="muted"),
                Annotation("mark", at="2026-09-21", value=95.2, label="High ₹95.2 L"),
                Annotation("mark", at="2026-07-27", value=61.8, label="Low ₹61.8 L"),
            ),
            alt_text="Receivables over 60 days, 13 weeks to the week of 19 Oct: ₹79.8 L; up from the week of 10 Aug.",
        ),
        "sparkline_marks": ChartSpec(
            id="demo:summary:marks:spark",
            kind="sparkline",
            title="Receivables over 60 days · 1 Quarter",
            unit=Unit(type="currency", code="INR", scale="l", decimals=1),
            period=Period("week", "2026-07-27", "2026-10-19"),
            series=(Series("now", "Receivables", "positive", _weeks("2026-07-27", R60), "smooth"),),
            annotations=(
                Annotation("vline", at="2026-08-10", label="10 Aug", role="muted"),
                Annotation("mark", at="2026-09-21", value=95.2, label="High ₹95.2 L"),
                Annotation("mark", at="2026-07-27", value=61.8, label="Low ₹61.8 L"),
            ),
            alt_text="Receivables over 60 days, 13 weeks to the week of 19 Oct: ₹79.8 L; up from the week of 10 Aug.",
        ),
    }


# Summary 1.1's demo line: a level that steps up in the week of 10 Aug (illustrative)
R60 = [61.8, 63.0, 88.4, 90.1, 91.3, 89.7, 93.0, 92.2, 95.2, 90.4, 86.1, 82.5, 79.8]


# --- /_components/stress (M11a): the components under real-data stress ---------------------
# Long customer names, 24 headline numbers, very large and very small ₹ values, negatives and
# empty states, every value through `fmt`. Playwright checks nothing overflows at 390 and 1440.

LONG = "Sri Venkateswara Textiles and Garment Exporters Private Limited (Tiruppur Unit II)"
VALUES = [48e10, 1.2345e11, 9.9e9, 4.62e7, -1.4e7, 2.16e6, 4999, 41.6, 0.4, 0.04, -0.04, 0]


def stress_ctx() -> dict[str, object]:

    tiles = []
    for i in range(24):
        v = VALUES[i % len(VALUES)]
        tiles.append(
            {
                "label": f"Net revenue after credit notes and rebates · {LONG[: 20 + i]}",
                "value": N.show(N.money(v), scale="auto"),
                "role": "negative" if v < 0 else "positive",
                # in the usual-range words every brief tile says (#295), never "vs band"
                "comparison": {
                    "kind": "band",
                    "text": f"{N.show(N.money(abs(v)), scale='auto')} "
                    + values.word("usual.below" if v < 0 else "usual.above"),
                },
                "stale": "as of Fri" if i % 7 == 0 else None,
                "spark": None,
            }
        )
    rows = {
        "headers": ["Customer", "Plant", "Last invoice", "Last 12 months"],
        "rows": [
            [
                LONG + f" #{i}",
                "Coimbatore",
                "Fri 9 Oct",
                N.show(N.money(VALUES[i % len(VALUES)]), scale="auto"),
            ]
            for i in range(12)
        ],
        "note": "Ranked by the last 12 months.",
        "more": 4000,
        "noun": "customers",
        "total": 4012,
    }
    cards = [
        {
            "id": "00000000-0000-0000-0000-00000000000" + str(i),
            "name": "Leadership and board review for " + LONG,
            "default": i == 0,
            "ready": i % 2 == 0,
            "time": "06:00",
            "title": f"{LONG} fell {N.show(N.money(-1.4e7), scale='auto')} while {LONG} grew {N.show(N.money(48e10), scale='auto')}",
            "scope": "All plants · " + LONG,
            "recipients": 4012,
            "ask": "Priya Menon, Head of Sales and Exports (South and West regions)",
        }
        for i in range(3)
    ]
    return {"tiles": tiles, "rows": rows, "cards": cards, "long": LONG}
