# SPDX-License-Identifier: Apache-2.0
"""A figure in its number's unit: the one formatter for the page, the email, the chat, the PDF and
the alt text (0.48 "One figure, one place", owner 4 Dec 2026).

`figure(unit, v, kind)` is the entry point: every metric value shown anywhere goes through it (or
the functions it names: `text`, `rounded`, `band`, `goal_value`, `goal_target`, `indicator_text`,
`chart_*`), never through a page's own unit switch. `tests/guards/test_one_formatter.py` fails when
a page applies `fmt.pct` / `fmt.num` / `fmt.money` / `fmt.inr` to a metric value itself.

- a ratio above 1 is a multiple ('2.9×'), a share (a percent, a ratio within 0–1) a percent, and a
  share's change is in points ('+2 points'), never a relative percent;
- days 'd' (a sentence says 'days': kind 'said'), hours 'h', metres 'm', money by `fmt.money`
  (crore, lakh or rupees; billions to dollars), a count whole;
- one goal wording (`goal_words`): "at today’s pace {projection} against the {target} goal".

The gate (figure style 9): words that are stored and hashed (finding words, a finding's chart
labels, a brief issue's body, the weather and its outlook, the forecasts-ahead files) take the new
forms only from figure style 9; a run sealed before replays its own (rule 2). One gate for all of
F1: the brief step seals the run's figure style as replay does (`othor/briefs/step.py`), so a
brief's words and a finding's words never disagree on the style.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from typing import Any

from othor.charts.spec import Unit
from othor.core import figtrace, fmt
from othor.core.numbers import N, join_range
from othor.engine.sweep_text import (
    entity_words,
    figure_tokens,
    money,
    named_parts,
    named_sides,
    plain_sides,
    plain_words,
)

# 0.39.1 (#157, a demo): a goal's money with paise keeps two decimals ('₹3.10 target', never
# '₹3.1'), and a watch's whole figure has no '.0' ('369', '29 days'). A run seals the style it
# wrote its files with (`figure_style` in its context); a run sealed before has none and
# replays with style 1, so its weather and forecasts-ahead files come back byte for byte.
# 3 (0.42, #171): an amount under 100 keeps three significant figures ('₹3.62', not '₹4'), and
# a money chart picks rupees when every value is under a lakh (a $1K), lakh when under a crore
# (the tile, What's ahead and its card's range bar drew ₹3.6 as 0.0000 Cr); a ratio above 1 is a
# multiple ('2.9×', #173); and finding words are clearer (`fmt.clearer_words`): two values that
# round alike get one more decimal, a money per month says its year too.
# 4 (fixes 0.42.1): finding words take text version 2 (`sweep_text.named_parts`): a step on one
# part names it, a group gone quiet names no source key and says its usual gap in plain words.
# 5 (0.42.2): finding words take text version 3 (`sweep_text.entity_words`): one account or
# partner gone quiet in its own words, plain singulars, "Exports’"; a count's chart labels
# without decimals once they reach 100 (#181).
# 6 (0.42.3): finding words take text version 4 (`sweep_text.plain_sides`): "the HDFC current
# account", and two systems that differ named in plain words.
# 7 (0.43.5, the 100-night run of 2 Dec, `fmt.units_said`): a money per month in its year's unit,
# metres charted whole (not lakh with no unit), a rupee rate charted in rupees.
# 8 (0.45, #253): finding words take text version 5 (`sweep_text.named_sides`): two figures of one
# source that differ are named by what each is ("Collections and bank credits in ERP").
# 9 (0.48, "One figure, one place"): every figure through one unit-aware formatter (`figure`): a
# goal breach's words in the goal's own unit and the one goal wording ("at today’s pace … against
# the … goal"), a cross-check's gap in its number's unit, a finding chart's average a multiple when
# the ratio is one ('2.9×'); a brief tile's change of a share in points and its goal target with
# its unit; a watched indicator in its number's unit (a count of 0.5 is never '50%'); What's ahead
# in the company's big money unit ($1M, not ₹1 Cr, for a USD company).
# 10 (0.48 F3): stored words keep their figures and meaning words as tokens beside the text
# (`othor.core.figtrace`, text version 6): a finding's words, a brief issue's body; every page
# fills them again through today's formatter. The texts themselves are as style 9 writes them.
# 11 (0.49.3, the 100-night run of 6 Dec): a figure's all-zero decimals dropped ('14%', never
# '14.0%', `fmt.trimmed`, #294); a range whose ends are the same figure said once, and finding
# words in text version 7 (`sweep_text.plain_words`: two numbers that stop moving together in
# plain words, #295); a brief tile against its usual range in the usual-range words ("1% below
# its usual range", never "−1% vs band", #295); a What's ahead value, its range and its card in
# one money unit, the one its largest figure is written in (#316).
# 12 (0.52, "Typed numbers"): a group of figures shown together is printed as one group by the
# typed formatter (`othor.core.numbers.N.group`): one scale, one number of decimals, all-zero
# decimals dropped. What's ahead's value and its range for every kind (#316, #131), a finding's
# "from … to …" pair (#294), the parts of a move and their total ("−₹0.19 Cr: South −₹1.40 Cr,
# West +₹1.21 Cr", #317 d), a breach chart's dated label in the chart's own scale and its range
# bar's labels (#316).
# 13 (0.52, owner 7 Dec 2026): a forecast breach's words and its chart in one scale: the breach's
# figures (what came in, what was expected, its likely range) and its chart's largest figure are
# one group: lakh only while every one is under ₹1 Cr, else crore (₹1 Cr and over; $M from $1M).
# Its words print that group and its chart (axis, points, dated label) is drawn in its scale:
# '₹0.94 Cr against the ₹0.55 Cr expected (likely range ₹0.45–0.64 Cr)' beside '31 Aug · ₹0.94
# Cr' on a chart that peaks at ₹1.02 Cr, never '₹94.2 L' beside it nor '₹102 L' on the chart.
# Before, the words kept their own scale and the chart its.
# 14 (the finding panel review, owner 7 Dec 2026): a move and its parts each in its own form by
# the one money rule ("moved −₹19 L: South −₹1.4 Cr, West +₹1.2 Cr"), so the total reads the same
# on the finding, its chart, Why? and How it's calculated; a money column in one unit (crore when
# any value reaches ₹1 Cr, else lakh when any reaches ₹1 L), a value that rounds to nothing in it
# '₹0' (`sweep_text.money_col`). Before, the parts were one group ('−₹0.19 Cr … −₹1.40 Cr') and
# a column mixed '₹11.2 L' with '₹0.08 Cr'.
# 15 (0.53.1, owner 7 Dec 2026): a figure's raw arguments kept beside stored words at the six
# places a night stores a result in (`figtrace.six_places`), so the same figure is one call on
# every platform (the macOS CI fail of PR #331: '11200607.36341' and '11200607.363410'); a
# spread chart's line named "average" alone, its end saying its own figure (#336, never
# 'average 4.3 d · 4.1 d'). Before, the arguments as written and the name held the average.
# 16 (0.54, #302): a concentration finding ("A few carry most of it") names its breakdown in the
# entity's own words from the Business Model ("Four branches now hold 61% of the claims paid",
# its why, its question and its chart) and says its consequence in general words ("most of this
# number rests on these four"); a breakdown without words still says customers and the order
# book. A keys cross-check between two tables of one source names each once ("107 first premiums
# have no matching policy after 7 days"), and "not a revenue figure" is said only for a sales
# amount (orders, invoices, sales, revenue, billing, dispatches). Before, as style 15 wrote them.
# 17 (0.55.1, #348): a concentration's action names what its finding names, by the same Business
# Model words ("Spread the load beyond your biggest branches: four branches now hold …"); a
# breakdown without words keeps "Win orders beyond your biggest customers". Before, always the
# customers' line.
# 18 (#390, 14 Dec 2026): a broken link names its two numbers in the pair's own order (the rule's
# "Freight moves with cases shipped"): the title, the "per" line and the question are about the
# first number, the one whose ratio to the other moved ("What changed in freight …?"). Before,
# the stored finding's entities in name order: "Cases shipped tracked freight …", "What changed
# in cases shipped …?" beside a freight-per-case figure.
# 19 (owner, 14 Dec 2026, option B of the parts-chart previews): a finding where one part hid
# another charts exactly those two parts, every other part folded into one grey bar named by the
# breakdown ("6 other channels"), then the total; a finding naming no pair charts the three largest
# moves, then "N others" (option C). A bar's figure goes inside it, in white, when there is no room
# beside it. Before, one bar per part that moved a fifth of the floor.
# 20 (0.61.1, owner 19 Dec 2026, #440 #452 #453): a move and its parts are one group again, in
# its words and on its chart's bars ("moved −₹0.19 Cr: South −₹1.40 Cr, West +₹1.21 Cr", one
# scale, one number of decimals; style 14 wrote each by the one money rule, "−₹19 L" beside
# "+₹1.21 Cr"); a pile-up under a limit says the limit and the band under it as one group ("₹5 L
# limit … the ₹0.5 L under it", never "₹50,000" beside "₹5 L"), its chart's bands and limit too;
# a two-sources chart with every record checked unmatched draws no chart (never "Matched · 0").
# 21 (the demo review, owner 21 Dec 2026): a time's widening spread says its middle 80% now and
# before ("The middle 80% now take 3.2 days to 4.9 days, against 3.7 days to 4.5 days before")
# and its verb ("doubled", "tripled") follows that range's width, never the hidden spread measure
# (1 Nov: "tripled" stood beside "the slowest tenth now take 4.9 days, up from 4.6 days"); a
# headline tile's change against last week names the known pattern either week falls in
# ("+378% vs week of 12 Oct · Diwali week"). Before, the slowest tenth alone, the verb from the
# spread measure, and the change with no pattern named. Also in 21 (#467) a part that is a range
# reads after its number ("Receivables over 90 days", never "in Over 90 days"); (#470) a chart in
# words never reads as a total ("Net revenue each month, 12 months to Oct; Oct: ₹4.62 Cr", never
# "last 12 months to Oct: ₹4.62 Cr"; a daily number read on some days says its readings); (#472)
# a pair finding's chart says "per metre" as its words do, never "per unit"; (#465) a Look back
# report made from 21 that looks a year ahead on a number with a goal states that year as the
# goal's forecast does ("For FY27, at today’s pace ₹57.2 Cr against the ₹60 Cr goal, most likely
# between ₹56.8 Cr and ₹57.6 Cr"), frozen with the report; its bottom-up scenario only behind the
# card's (i). A report made before keeps its scenario as its one figure (replay).
# 22 (0.61.19, #541 #542, the demo review of 29 Dec 2026): days under 10 keep one decimal, as
# hours do, and a forecast breach in days writes its four figures as one group ("4.5 d against the
# 4 d expected … (likely range 3.8–4.1 d)", never "4 d against the 4 d expected"); a quiet day's
# update never says "back to its usual level" for a number its tile puts outside its usual range.
# 23 (#350): a money range (`band`: the Outlook's likely ranges, a goal's band) is one group by
# the typed formatter, in the unit its ends need, a goal's target in the group while it is at most
# ten times the range: '₹4.8–5.2 L', '$48–52K', '−₹2.43 Cr to ₹2.38 Cr'. Before, always in crore
# or millions to one decimal: '₹0.0–0.1 Cr' for ₹4.8 L to ₹5.2 L, and the minus inside the symbol
# ('₹−5.0–5.0 Cr').
# 24 (#351): a range across zero keeps both ends, each with its sign: '−3% to 3%', '−12 to 12'.
# Before, ends that read alike but for the sign were said once, as the negative end alone ('−3%').
FIGURE_STYLE = "24"
_STYLE: ContextVar[str] = ContextVar("figure_style", default=FIGURE_STYLE)


@contextmanager
def figure_style(style: str | None) -> Iterator[None]:
    """Figures written in a sealed run's style (replay); None: tonight's."""
    token = _STYLE.set(str(style or FIGURE_STYLE))
    try:
        with (
            fmt.small_figures(_style(3)),
            fmt.multiples(_style(3)),
            fmt.clearer_words(_style(3)),
            named_parts(_style(4)),
            entity_words(_style(5)),
            plain_sides(_style(6)),
            fmt.units_said(_style(7)),
            named_sides(_style(8)),
            figure_tokens(_style(10)),
            fmt.no_trailing_zeros(_style(11)),
            plain_words(_style(11)),
            figtrace.six_places(_style(15)),
            fmt.day_parts(_style(22)),
        ):
            yield
    finally:
        _STYLE.reset(token)


def _style(n: int) -> bool:
    s = _STYLE.get()
    return s.isdigit() and int(s) >= n


def style_at_least(n: int) -> bool:
    """Whether figures are written in figure style `n` or later (a run sealed before: its own)."""
    return _style(n)


# A forecast's 80% interval in plain words (0.50, #295's principle): every page, email and PDF
# says "likely range", never "80% band"; the level lives in the provenance behind the (i).
LIKELY_RANGE = "likely range"


def likely_range(band_text: str) -> str:
    """'likely range ₹54.1–59.2 Cr' from figure style 11; before, as a sealed run wrote it
    ('80% band ₹54.1–59.2 Cr')."""
    return f"{LIKELY_RANGE} {band_text}" if _style(11) else f"80% band {band_text}"


@figtrace.recorded("values.one_place")
def one_place(v: Any) -> str:
    """To one decimal, a whole figure without '.0' (#157): '2.5', '369'."""
    s = fmt.num(Decimal(str(v)), decimals=1)
    return s[:-2] if _style(2) and s.endswith(".0") else s


def _paise(unit: str | None, like: Any) -> bool:
    """A goal's money figure keeps paise when the goal's own target has them (#157): a rate
    ('₹3.10' a litre), or a small amount (under ₹100); never crore or lakh."""
    if like is None or not _style(2) or places(like) == 0:
        return False
    return unit == "inr_per_metre" or (unit == "inr" and abs(Decimal(str(like))) < 100)


@figtrace.recorded("values.text")
def text(unit: str | None, v: Any) -> str:
    d = Decimal(str(v))
    if unit == "inr":
        return money(d)
    if unit == "inr_per_metre":
        return fmt.inr_plain(d)
    if unit == "days":
        return N.show(N.days(d))  # '4.5 d' under 10 days (#541), '46 d' from there
    if unit == "hours":  # #146: a duration in hours, to one decimal, a whole figure without '.0'
        return f"{_hours(d)} h"
    if unit in ("percent", "ratio"):
        return fmt.pct(d) if fmt.is_share(unit, d) else fmt.times(d)  # 2.9×, never 290% (#173)
    if unit == "metres":
        return f"{fmt.num(d)} m"
    return fmt.num(d, decimals=1) if d != d.to_integral_value() else fmt.num(d)


def _hours(d: Decimal) -> str:
    return fmt.num(d, decimals=1).removesuffix(".0")


def _share(d: Decimal) -> str:
    """A ratio's 0–1 share in percent, to one decimal at most: '95', '95.5' (#173)."""
    return fmt.num(d * 100, decimals=1).removesuffix(".0")


# 0.28 (M28.1): a typed target read back in its unit, the way `text` writes it. Money takes the
# Indian and Western short words; a percent is stored as a fraction.
_SCALE = {
    "cr": Decimal("1e7"),
    "crore": Decimal("1e7"),
    "crores": Decimal("1e7"),
    "l": Decimal("1e5"),
    "lakh": Decimal("1e5"),
    "lakhs": Decimal("1e5"),
    "lac": Decimal("1e5"),
    "lacs": Decimal("1e5"),
    "k": Decimal("1e3"),
    "m": Decimal("1e6"),
    "mn": Decimal("1e6"),
    "million": Decimal("1e6"),
    "b": Decimal("1e9"),
    "bn": Decimal("1e9"),
    "billion": Decimal("1e9"),
}
_HOURS = ("hours", "hour", "hrs", "hr", "h")  # '6 h', '6 hours', '6hrs' (#146)
_TAILS = ("days", "day", "d", " m", " metres", "percent", "%")
_NUMBER = re.compile(r"^-?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?$")


def parse(unit: str | None, text: str) -> Decimal:
    """Raises ValueError when `text` isn't a number in this unit."""
    t = text.strip().lower().replace(fmt.MINUS, "-").replace("₹", "").replace("$", "")
    t = re.sub(r"\brs\b\.?", "", t).strip()
    tails = _HOURS if unit == "hours" else _TAILS
    for tail in tails:
        if unit in ("days", "hours", "metres", "percent", "ratio") and t.endswith(tail):
            t = t[: -len(tail)].strip()
            break
    scale = Decimal(1)
    if unit not in ("percent", "ratio", "days", "hours", "metres"):
        m = re.match(r"^(.*?)\s*([a-z]+)$", t)
        if m and m.group(2) in _SCALE:
            t, scale = m.group(1).strip(), _SCALE[m.group(2)]
    if not _NUMBER.match(t):
        raise ValueError(text)
    v = Decimal(t.replace(",", "")) * scale
    return v / 100 if unit in ("percent", "ratio") else v


def _money(small: bool) -> tuple[Unit, float]:
    from othor.engine.finding_charts import money_unit, small_money_unit

    return small_money_unit() if small else money_unit()


def small_money(values: Any) -> bool:
    """A money chart whose values all stay under ₹1 Cr ($1M) is drawn in ₹ lakh ($ thousands)
    (0.28.4: Average order value at ₹1.8 L was drawn as ₹0.02 Cr)."""
    from othor.engine.finding_charts import money_unit

    big = Decimal(str(money_unit()[1]))
    vals = [abs(Decimal(str(v))) for v in values]
    return bool(vals) and max(vals) < big


PLAIN = "plain"  # a money chart in rupees (dollars), every value under a lakh ($1K) (#171)
TIMES = "times"  # a ratio chart of a multiple, not a percent (#173)


def chart_scale(unit: str | None, vals: Any, *, small_before: bool = False) -> bool | str:
    """A money chart's scale for its values, for `chart_unit` and `chart_value`: from figure
    style 3, PLAIN rupees when every value is under a lakh ($1K) (#171: ₹3.6 a litre drew as
    0.0000 Cr); otherwise as each chart drew before: lakh ($ thousands, True) under a crore where
    the chart already moved to it (`small_before`, 0.28.4), else crore ($ millions, False).
    A ratio whose values leave 0–1 is drawn as a multiple (TIMES, #173), not a percent."""
    if unit == "ratio":
        vs = [v for v in vals if v is not None]
        return TIMES if _style(3) and not fmt.is_share(unit, *vs) else False
    if unit != "inr":
        return False
    vs = [abs(Decimal(str(v))) for v in vals if v is not None]
    if _style(3):
        from othor.engine.finding_charts import small_money_unit

        if vs and max(vs) < Decimal(str(small_money_unit()[1])):
            return PLAIN
    return small_money(vs) if small_before else False


def chart_unit(unit: str | None, small: bool | str = False) -> Unit:
    if unit == "inr" and small == PLAIN:
        return Unit("currency", fmt.currency(), "none", 2)
    if unit == "inr":  # ₹ crore, or $ millions (M15.6); lakh / thousands when all are small
        return _money(bool(small))[0]
    if unit == "days":
        return Unit("days", decimals=0)
    if unit == "hours":
        return Unit("hours", decimals=1)
    if unit == "ratio" and small == TIMES:  # a multiple, drawn '2.9×' from figure style 10
        return Unit("times" if _style(10) else "ratio", decimals=1)
    if unit in ("percent", "ratio"):
        return Unit("percent", decimals=0)
    if unit == "metres":
        return Unit("metres", decimals=0)
    if unit == "inr_per_metre" and fmt.said_units():  # 0.43.5: "₹41.4" on the chart, not "41.4"
        return Unit("currency", fmt.currency(), "none", 1)
    return Unit("count", decimals=1)


def chart_value(unit: str | None, v: Any, small: bool | str = False) -> float:
    """The value as the chart's axis shows it (₹ in crore, $ in millions; lakh / thousands when
    the chart is small money; rupees or dollars as they are on a PLAIN chart, #171)."""
    d = Decimal(str(v))
    if unit != "inr" or small == PLAIN:
        return float(d)
    return float(d / Decimal(str(_money(bool(small))[1])))


_NO_UNIT = object()


@figtrace.recorded("values.indicator_text")
def indicator_text(
    v: Any, kind: str | None, unit: Any = _NO_UNIT, decimals: int | None = None
) -> str:
    """A watched indicator's value (Sweep's Watching tab, the watch form, a watch's label and the
    brief's Watching line and actions): a change against the average as a signed percent, a
    finding's count whole, a value in its number's own unit ('29 days', '₹64 L', '95%', '2.9×');
    `decimals` adds precision when a value and its limit would read alike.

    Without a unit (a caller from before 0.48, or a number the spec doesn't name) a value under 1
    reads as a percent. From figure style 9 a known unit decides: a count of 0.5 is never '50%', a
    ratio of 2.9 is '2.9×'."""
    d = Decimal(str(v))
    if unit is not _NO_UNIT:
        if unit == "days" and kind in ("value", "spread"):
            shown = one_place(d) if decimals is None else fmt.num(d, decimals=decimals)
            return f"{shown} days"  # '29 days', never '29.0 days' (#157)
        if unit == "inr" and kind == "value":
            if _style(9) and decimals is None:
                return text(unit, d)  # the one money rule ('₹64 L')
            return fmt.inr(d) if decimals is None else fmt.inr(d, decimals=decimals)
        if _style(9) and kind == "value" and unit:  # a known unit decides (an unknown: as before)
            if unit in ("percent", "ratio"):
                if fmt.is_share(unit, d):
                    return fmt.pct(d, decimals=decimals or 0)
                return fmt.times(d, decimals=1 if decimals is None else decimals)
            if unit == "hours":
                shown = _hours(d) if decimals is None else fmt.num(d, decimals=decimals)
                return f"{shown} hours"
            return one_place(d) if decimals is None else fmt.num(d, decimals=decimals)
        if decimals is not None and kind == "value" and abs(d) < 1:
            return fmt.pct(d, decimals=decimals)
        if decimals is not None and kind not in ("vs_average", "finding_slot"):
            return fmt.num(d, decimals=decimals)
    if kind == "vs_average":
        return fmt.pct(d, sign=True)
    if kind == "finding_slot":
        return fmt.num(d)
    if abs(d) < 1 and kind == "value":
        return fmt.pct(d)
    return one_place(d)


def places(v: Any, most: int = 2) -> int:
    """How many decimals a typed figure carries: '3.5' → 1, '45' → 0, '45.00' → 0 (#147)."""
    d = Decimal(str(v)).normalize()
    exp = d.as_tuple().exponent
    return min(most, max(0, -exp)) if isinstance(exp, int) else 0


@figtrace.recorded("values.rounded")
def rounded(unit: str | None, v: Any, like: Any = None) -> str:
    """A goal's figure with no false precision: ₹ crore to one decimal (₹57.2 Cr, ₹60 Cr), a
    count whole (#148), days and other numbers to the decimals of the goal's own target (`like`,
    at most two): a 3.5 d target tracks at 3.6 d, never '4 d' (#147). Without `like`, as before
    #147: days whole, other numbers to one decimal (a goal's figure always passes its target).
    Money whose target has paise keeps two decimals: '₹3.10', tracking '₹3.24' (#157)."""
    d = Decimal(str(v))
    if _paise(unit, like):
        return fmt.inr_plain(d, decimals=2)
    if unit == "inr":
        return fmt.inr_cr_rounded(d)
    if unit == "inr_per_metre":
        return fmt.inr_plain(d)
    if unit == "count":
        return fmt.num(d)
    if unit == "ratio" and _style(3):  # one rule with the tile (#173): 95% or 2.9×
        return _share(d) + "%" if fmt.is_share(unit, d) else fmt.times(d)
    if unit == "percent" and _style(3):  # stored as a fraction: 96%, never "1.0" (0.45.1, ABG)
        return _share(d) + "%"
    if unit in ("percent", "ratio"):
        return fmt.num(d, decimals=1)
    if unit == "hours":
        return (f"{fmt.num(d, decimals=places(like))}" if like is not None else _hours(d)) + " h"
    n = places(like) if like is not None else (0 if unit == "days" else 1)
    if unit == "days":
        return f"{fmt.num(d, decimals=n)} d"
    return fmt.num(d, decimals=n)


@figtrace.recorded("values.goal_target")
def goal_target(unit: str | None, v: Any) -> str:
    """A goal's own target, to its own decimals: 'at most 3.5 d' (#147), '2,27,200' (#148)."""
    return rounded(unit, v, like=v)


@figtrace.recorded("values.goal_value")
def goal_value(unit: str | None, v: Any, like: Any = None) -> str:
    """A goal's figure where a page writes figures the way `text` does: days to the target's
    decimals (#147), counts whole (#148), money with paise when the target has them (#157),
    every other unit as `text`."""
    keep = unit in ("days", "hours", "count") or _paise(unit, like)
    return rounded(unit, v, like=like) if keep else text(unit, v)


@figtrace.recorded("values.text_band")
def text_band(unit: str | None, lo: Any, hi: Any) -> str:
    """A range written the way `text` writes each end, the shared unit once (0.28.4, 100-night
    test: "₹0.55 Cr–₹0.78 Cr" beside "₹51.5–63.1 Cr"): '₹0.55–0.78 Cr', '₹5.8–7.1 L',
    '74,778–1,25,000 m'; ends in different units stay whole: '₹8.7 L–₹1.2 Cr'."""
    if unit == "days" and _style(22):  # one number of decimals at both ends (#541)
        return join_range(*N.group([N.days(lo), N.days(hi)]))
    a, b = text(unit, lo), text(unit, hi)
    if a == b and _style(11):  # one figure at both ends is said once (#294)
        return a
    tail_a = a.rsplit(" ", 1)[1] if " " in a else ""
    tail_b = b.rsplit(" ", 1)[1] if " " in b else ""
    if tail_a != tail_b:
        return f"{a}–{b}"
    head = a.removesuffix(" " + tail_a) if tail_a else a
    sym = fmt.currency_symbol()
    tail = b.removeprefix(sym) if head.startswith(sym) and b.startswith(sym) else b
    return f"{head}–{tail}"


@figtrace.recorded("values.band")
def band(unit: str | None, lo: Any, hi: Any, like: Any = None) -> str:
    """'₹55.9–58.5 Cr', '38–44 d', '3.4–3.9 d' for a 3.5 d target, a count whole; from figure
    style 11 one figure at both ends is said once ('100%', never '100–100%', #294)."""
    got = _band(unit, lo, hi, like)
    return _once(got) if _style(11) else got


_LEGACY_ENDS = re.compile(r"^(\D*?)([\d.,]+)–([\d.,]+)(\D*)$")
_SIGNED_ENDS = re.compile(r"^([^\d−]*)(−?[\d.,]+)–(−?[\d.,]+)(\D*)$")


def _once(text: str) -> str:
    """A range written with the same figure at both ends, as that figure: '₹5.8–5.8 L' → '₹5.8 L',
    '100–100%' → '100%'. Keep the sign with its number when comparing rounded ends."""
    m = (_SIGNED_ENDS if _style(24) else _LEGACY_ENDS).match(text)
    if not m:
        return text
    prefix, low, high, suffix = m.groups()
    if low == high:
        if low.startswith("−"):
            return f"−{prefix}{low[1:]}{suffix}"
        return f"{prefix}{low}{suffix}"
    if low.startswith("−") and not high.startswith("−"):
        # Repeat currency and percent on both ends, but share a trailing unit like " d".
        low_suffix = suffix if prefix or suffix in ("%", "×") else ""
        return f"−{prefix}{low[1:]}{low_suffix} to {prefix}{high}{suffix}"
    return text


_TARGET_REACH = 10  # a target up to this many times a money range shares the range's unit (#350)


def _band(unit: str | None, lo: Any, hi: Any, like: Any = None) -> str:
    a, b = Decimal(str(lo)), Decimal(str(hi))
    if _paise(unit, like):
        return fmt.inr_plain_band(a, b, decimals=2)  # '₹3.05–3.41' for a ₹3.10 target (#157)
    if unit == "inr":
        if _style(23):  # #350: in the unit its ends need, with a goal's target beside it
            group = [a, b]
            # a target far above the range would round its ends away: '₹4.8–5.2 L' beside a
            # ₹60 Cr target, never '<₹0.1 Cr to ₹0.1 Cr'
            if like is not None:
                target = Decimal(str(like))
                if abs(target) <= _TARGET_REACH * max(abs(a), abs(b)):
                    group.append(target)
            return join_range(*grouped(unit, tuple(group))[:2])
        return fmt.inr_cr_band(a, b)
    if unit == "inr_per_metre":
        return fmt.inr_plain_band(a, b)
    if unit == "count":
        return f"{fmt.num(a)}–{fmt.num(b)}"
    if unit == "ratio" and _style(3):  # '90–97%' or '2.2–3.6×' (#173)
        if fmt.is_share(unit, a, b):
            return f"{_share(a)}–{_share(b)}%"
        return f"{fmt.num(a, decimals=1)}–{fmt.num(b, decimals=1)}×"
    if unit == "percent" and _style(3):  # '92–100%', never '0.9–1.0' (0.45.1, ABG demo)
        return f"{_share(a)}–{_share(b)}%"
    if unit in ("percent", "ratio"):
        return f"{fmt.num(a, decimals=1)}–{fmt.num(b, decimals=1)}"
    if unit == "hours":
        if like is None:
            return f"{_hours(a)}–{_hours(b)} h"
        n = places(like)
        return f"{fmt.num(a, decimals=n)}–{fmt.num(b, decimals=n)} h"
    n = places(like) if like is not None else (0 if unit == "days" else 1)
    if unit == "days":
        return f"{fmt.num(a, decimals=n)}–{fmt.num(b, decimals=n)} d"
    return f"{fmt.num(a, decimals=n)}–{fmt.num(b, decimals=n)}"


# --- the one entry point (0.48, "One figure, one place") ----------------------------------------

KINDS = ("level", "card", "fine", "said", "change", "relative", "band", "goal", "target")


@figtrace.recorded("values.figure")
def figure(
    unit: str | None,
    v: Any,
    kind: str = "level",
    *,
    like: Any = None,
    hi: Any = None,
    among: tuple[Any, ...] = (),
    decimals: int | None = None,
) -> str:
    """A metric's figure in its unit, the one way every page writes it.

    - ``level``: the figure as a tile writes it ('₹4.62 Cr', '45 d', '38%', '2.9×', '1,234');
    - ``card``: a figure on a card or in a chat answer: a share to one decimal at most ('3.2%'),
      days keeping a part of a day ('4.3 d', #265), every other figure as ``level``;
    - ``fine``: one more place, for two figures side by side that must not read alike ('38.4%',
      '2.93×', '45.3 d');
    - ``said``: in a sentence ('45.3 days', '38.4%'); `decimals` as the sentence needs;
    - ``change``: a signed change in the number's own unit ('−₹1.4 Cr', '+2.3 d', '+2 points' for
      a share, '+0.3×' for a multiple); `among`: the two levels compared, which decide whether a
      ratio is a share or a multiple;
    - ``relative``: a signed relative change ('+12%'), or, for a share, its change in points;
      `v` is the fraction, `among` the levels (before, after);
    - ``band``: a range from `v` to `hi` ('₹55.9–58.5 Cr'; with `like`, a goal's band);
    - ``goal`` / ``target``: a goal's projection (to its target's decimals, `like`) or target."""
    if kind == "level":
        return text(unit, v)
    if kind == "card":
        return days_fine(v) if unit == "days" else share_fine(unit, v)
    if kind == "fine":
        return fine(unit, v)
    if kind == "said":
        return said(unit, v, 1 if decimals is None else decimals)
    if kind == "change":
        return change(unit, v, among=among)
    if kind == "relative":
        return relative(unit, v, among=among)
    if kind == "band":
        return text_band(unit, v, hi) if like is None else band(unit, v, hi, like=like)
    if kind == "goal":
        return goal_value(unit, v, like=like)
    if kind == "target":
        return goal_target(unit, v)
    raise ValueError(kind)


@figtrace.recorded("values.fine")
def fine(unit: str | None, v: Any) -> str:
    """A figure with one more place than `text`: two values that differ but would read alike
    ('1% → 1%') are told apart (owner, 27 Nov 2026)."""
    d = Decimal(str(v))
    if unit in ("percent", "ratio") and fmt.is_share(unit, d):
        return fmt.pct(d, decimals=1)
    if unit in ("percent", "ratio"):
        return fmt.times(d, decimals=2)
    if unit == "days":
        return f"{fmt.num(d, decimals=1)} d"
    if unit == "hours":
        return fmt.hours(d, decimals=2)
    if unit == "metres":
        return f"{fmt.num(d, decimals=1)} m"
    if unit in (None, "", "count", "number"):
        return fmt.num(d, decimals=2)
    return text(unit, d)


@figtrace.recorded("values.share_fine")
def share_fine(unit: str | None, v: Any) -> str:
    """A share to one decimal at most ('3.2%', '4%'), every other figure as `text` (0.47.1, ABG:
    a finding's card and its steps write a share alike)."""
    d = Decimal(str(v))
    if unit in ("percent", "ratio") and fmt.is_share(unit, d):
        return _share(d) + "%"
    return text(unit, d)


@figtrace.recorded("values.said")
def said(unit: str | None, v: Any, decimals: int = 1, *, whole: bool | None = None) -> str:
    """A figure in a sentence (Sweep's words): '4.1 days', '6.5 hours', '38.4%', '2.9×', money by
    the one money rule, a count of 100 or more whole ('38,551', from text version 3); from figure
    style 11 without all-zero decimals ('14%', '4 days', a count '68', #294 #319) and with its
    unit ('₹52.9 a metre', '1,75,436 metres', #319)."""
    return fmt.trimmed(_said(unit, v, decimals, whole))


def _said(unit: str | None, v: Any, decimals: int, whole: bool | None) -> str:
    from othor.engine.sweep_text import v3

    if unit == "inr":
        return money(v)
    if unit == "days":
        return f"{fmt.num(v, decimals=decimals)} days"
    if unit == "hours":
        return f"{fmt.num(v, decimals=decimals)} hours"
    if unit in ("percent", "ratio"):
        if fmt.is_share(unit, v):  # #173: a ratio above 1 is a multiple
            return fmt.pct(v, decimals=decimals)
        return fmt.times(v, decimals=decimals)
    if _style(11) and unit == "inr_per_metre":  # #319: '₹52.9 a metre', never a bare '52.9'
        return f"{fmt.inr_plain(v)} a metre"
    if _style(11) and unit == "metres":  # #319: '1,75,436 metres', never a bare '1,75,436'
        return f"{fmt.num(v)} metres"
    if whole is None:
        whole = abs(Decimal(str(v))) >= 100
    if v3() and decimals == 1 and whole:
        decimals = 0  # version 3 (#183): a count of 100 or more is whole ("38,551", not ".3")
    return fmt.num(v, decimals=decimals)


@figtrace.recorded("values.points")
def points(d: Any, *, sign: bool = True) -> str:
    """A share's change in points: '+2 points', '−0.5 points', '+1 point'; '0 points' unsigned."""
    x = Decimal(str(d))
    txt = fmt.num(abs(x) * 100, decimals=1).removesuffix(".0")
    head = "" if txt == "0" or not sign else (fmt.MINUS if x < 0 else "+")
    return f"{head}{txt} point{'' if txt == '1' else 's'}"


@figtrace.recorded("values.change")
def change(unit: str | None, v: Any, *, among: tuple[Any, ...] = ()) -> str:
    """A signed change in the number's own unit: '−₹1.4 Cr', '+2.3 d', '+2 points' (a share),
    '+0.3×' (a multiple). Promoted from Data Spy's `moved` (0.47.1) so every page says a change
    the same way."""
    x = Decimal(str(v))
    if unit == "inr":
        return fmt.money(x, sign=True)
    if unit in ("percent", "ratio"):
        if fmt.is_share(unit, *(among or (x,))):
            return points(x)
        return fmt.times(x, sign=True)
    # a change of a few hours never reads '+0 d' (#265): a part of a day is kept
    s = days_fine(abs(x)) if unit == "days" else text(unit, abs(x))
    return (fmt.MINUS if x < 0 else "+" if x > 0 else "") + s


@figtrace.recorded("values.relative")
def relative(
    unit: str | None, fraction: Any, *, among: tuple[Any, ...] = (), decimals: int = 0
) -> str:
    """A signed relative change ('+12%', '−3%'); a share moves in points, never in a percent of
    itself ('+2 points' for 40% → 42%): give the two levels in `among`."""
    if among and fmt.is_share(unit, *among) and len(among) == 2:
        a, b = (Decimal(str(x)) for x in among)
        return points(b - a)
    return fmt.pct(Decimal(str(fraction)), decimals=decimals, sign=True)


def no_change(unit: str | None, fraction: Any, *, among: tuple[Any, ...] = ()) -> bool:
    """Whether a change rounds to nothing in the words `relative` writes."""
    if among and fmt.is_share(unit, *among) and len(among) == 2:
        a, b = (Decimal(str(x)) for x in among)
        return points(b - a, sign=False) == "0 points"
    return fmt.pct(abs(Decimal(str(fraction)))) == "0%"


def big_money() -> Decimal:
    """The company's big money unit, the one a figure in it is rounded in: a crore, or $1M."""
    return fmt.MILLION if fmt.is_usd() else fmt.CRORE


@figtrace.recorded("values.goal_words")
def goal_words(unit: str | None, projection: Any, target: Any) -> str:
    """The one goal wording (owner, 4 Dec 2026): 'at today’s pace ₹57.2 Cr against the ₹60 Cr
    goal', each figure to the target's own decimals in its unit. The status (Off track, At risk,
    On track: `goal_tag`) stays a computed chip beside it."""
    return (
        f"at today’s pace {goal_figure(unit, projection, target)} against the "
        f"{goal_figure(unit, target, target)} goal"
    )


@figtrace.recorded("values.goal_figure")
def goal_figure(unit: str | None, v: Any, target: Any) -> str:
    """A goal's figure (its projection, its target, a bound) to the target's decimals, in its
    unit: '₹57.2 Cr', '44 d', '3.6 d' for a 3.5 d target, '95.5%', '2.9×', '1,75,436 m'."""
    if unit == "metres":
        return text(unit, v)
    if unit in ("percent", "ratio"):
        return rounded(unit, v, like=target)
    return goal_value(unit, v, like=target)


@figtrace.recorded("values.days_fine")
def days_fine(d: Any, places: int | None = None) -> str:
    """#265 (0.45): a figure in days under 100 keeps its part of a day ('4.3 d', '0.3 d'); a whole
    number stays whole; under a tenth of a day takes two places."""
    x = Decimal(str(d))
    if places is None:
        whole = x == x.to_integral_value() or abs(x) >= 100
        places = 0 if whole else 2 if abs(x) < Decimal("0.05") else 1
    return f"{fmt.num(x, decimals=places)} d"


def column(unit: str | None, vals: list[Any], *, signed: bool = False) -> list[str]:
    """One style down a table column (0.43.2: "+₹41,328" sat beside "₹3.51 L"): a money column
    with an amount of a lakh or more writes its smaller amounts in lakh too; a days column with a
    part of a day on one row keeps it on every row; a share's change in points."""
    ds = [Decimal(str(v)) for v in vals]

    def one(d: Decimal) -> str:
        if not signed or d == 0:
            return days_fine(d) if unit == "days" else text(unit, d)
        if unit == "days":
            return ("+" if d > 0 else fmt.MINUS) + days_fine(abs(d))
        return change(unit, d)

    if unit == "days":
        ps = [0 if d == d.to_integral_value() or abs(d) >= 100 else 1 for d in ds]
        if max(ps, default=0):
            out = []
            for d in ds:
                t = days_fine(abs(d), 2 if 0 < abs(d) < Decimal("0.05") else 1)
                head = ("+" if d > 0 else fmt.MINUS) if signed and d else fmt.MINUS if d < 0 else ""
                out.append(head + t)
            return out
    if unit != "inr" or fmt.is_usd():
        return [one(d) for d in ds]
    big = any(abs(d) >= fmt.LAKH for d in ds)
    out = []
    for d in ds:
        if big and 0 < abs(d) < fmt.LAKH:
            body = fmt.inr(abs(d), unit="l", decimals=2)
            if signed:
                out.append(("+" if d > 0 else fmt.MINUS) + body)
            else:
                out.append((fmt.MINUS if d < 0 else "") + body)
        else:
            out.append(one(d))
    return out


def _below_big(*vals: Decimal) -> bool:
    """Every amount under the big money unit: a crore (a run sealed before figure style 9 kept a
    crore for a USD company too), or $1M from figure style 9."""
    big = big_money() if _style(9) else fmt.CRORE
    return max(abs(x) for x in vals) < big


_MONEY_WORDS = {" Cr": fmt.CRORE, " L": fmt.LAKH, "B": fmt.BILLION, "M": fmt.MILLION}
_MONEY_WORDS_USD = {"B": fmt.BILLION, "M": fmt.MILLION, "K": fmt.THOUSAND}


def money_group(*vals: Any) -> str | None:
    """The money unit a group of figures of one number shares (#316, figure style 11): the one
    the largest of them is written in by the one money rule (' Cr', ' L', 'M', 'K', '' for
    rupees or dollars); None before figure style 11 or for an empty group."""
    vs = [abs(Decimal(str(v))) for v in vals if v is not None]
    if not vs or not _style(11):
        return None
    top = money(max(vs))
    words = _MONEY_WORDS_USD if fmt.is_usd() else _MONEY_WORDS
    return next((w for w in words if top.endswith(w)), "")


def _in_group(v: Any, word: str) -> str:
    """`v` in the group's money unit, three significant figures, trailing zeros dropped."""
    words = _MONEY_WORDS_USD if fmt.is_usd() else _MONEY_WORDS
    div = words.get(word, Decimal(1))
    return fmt.money_in(Decimal(str(v)) / div, word)


@figtrace.recorded("values.ahead_value")
def ahead_value(unit: str | None, v: Any, like: Any = None, *, among: tuple[Any, ...] = ()) -> str:
    """A What's ahead figure (the brief's card, the Forecasts page), as precise as it needs to be:
    money under the big unit as `text` writes it (lakh under ₹1 Cr), metres whole ('1,75,436 m',
    0.28.4), a count whole (owner, 15 Nov 2026), every other figure as a goal's (`rounded`, to the
    decimals of a goal's target `like`, #147). From figure style 11 money in the unit of its
    group `among` (the value, its range): '₹0.99 Cr' beside '₹0.86–1.12 Cr', never '₹99.1 L'
    (#316)."""
    d = Decimal(str(v))
    if _style(12) and among:  # one group with its range, every kind (#316, #131)
        return grouped(unit, (d, *among), like=like)[0]
    word = money_group(d, *among) if unit == "inr" and among else None
    if word is not None:
        return _in_group(d, word)
    if unit == "inr" and _below_big(d):
        return text(unit, d)
    if unit == "metres":
        return f"{fmt.num(d)} m"
    if unit == "count":
        return fmt.num(d.quantize(Decimal(1)))
    return rounded(unit, d, like=like)


@figtrace.recorded("values.ahead_band")
def ahead_band(unit: str | None, lo: Any, hi: Any, *, among: tuple[Any, ...] = ()) -> str:
    """A What's ahead range: '₹5.8–7.1 L', '106–122', '74,778–1,25,000 m', '₹55.9–58.5 Cr'. From
    figure style 11 money in the unit of its group (the ends and `among`, the value expected),
    each end to three figures: '₹0.86–1.12 Cr', never '₹0.9–1.1 Cr' beside '₹99.1 L' (#316)."""
    a, b = Decimal(str(lo)), Decimal(str(hi))
    if _style(12):  # one group with the value it ranges around, every kind (#316, #131)
        x, y = grouped(unit, (a, b, *among))[:2]
        return join_range(x, y)
    word = money_group(a, b, *among) if unit == "inr" else None
    if word is not None:
        x, y = _in_group(a, word), _in_group(b, word)
        if x == y:
            return x
        sym = fmt.currency_symbol()
        return f"{x.removesuffix(word)}–{y[len(sym) :] if y.startswith(sym) else y}"
    if unit == "inr" and _below_big(a, b):
        return text_band(unit, a, b)
    if unit == "count":
        return f"{fmt.num(a.quantize(Decimal(1)))}–{fmt.num(b.quantize(Decimal(1)))}"
    if unit == "metres":
        return f"{fmt.num(a)}–{fmt.num(b)} m"
    return band(unit, a, b)


# --- a group of figures shown together (0.52, figure style 12) ----------------------------------


def grouped(
    unit: str | None,
    vals: tuple[Any, ...],
    *,
    like: Any = None,
    sign: bool = False,
    said: bool = False,
) -> list[str]:
    """Figures of one number shown together, as one group of typed values (`N.group`): one scale,
    one number of decimals ('₹0.99 Cr' beside '₹0.86–1.12 Cr'; '97%' beside '94–99%'); a goal's
    days and hours to its target's decimals (`like`, #147)."""
    dec = places(like) if like is not None and unit in ("days", "hours") else None
    if unit == "count":
        dec = 0
        # #334 (figure style 14, 0.53): a count under 100 as its tile says it ('3.5', `text`),
        # to one decimal, zeros left out; whole from 100 (before: every count whole, '3' beside 3.5)
        nums = [abs(Decimal(str(x))) for x in vals if x is not None]
        if _style(14) and nums and max(nums) < 100:
            dec = None if all(x == x.to_integral() for x in nums) else 1
    vs = [None if x is None else N.of(unit, x) for x in vals]
    return N.group(vs, decimals=dec, sign=sign, said=said)


def in_chart(unit: str | None, v: Any, chart: Unit) -> str:
    """A figure written on a chart in the chart's own scale (figure style 12): '31 Aug · ₹0.94 Cr'
    on a crore chart, never '₹94.2 L' beside its '₹0.76 Cr' (#316); every other figure as `text`.
    A run sealed before writes `text`."""
    if not _style(12) or chart.type != "currency":
        return text(unit, v)
    scale = chart.scale if chart.scale != "none" else "plain"
    return N.group([N.money(v)], scale=scale)[0]


@figtrace.recorded("values.member")
def member(
    unit: str | None,
    v: Any,
    among: tuple[Any, ...] = (),
    *,
    sign: bool = False,
    said: bool = False,
    decimals: int | None = None,
) -> str:
    """`v` as it reads in the group of figures it is shown with (`among`; figure style 12): the
    parts of a move and their total, a "from … to …" pair. Kept as one token in stored words, so
    a page writes it again in its group. Before figure style 12 a sealed run's own words never
    call it."""
    vs = [N.of(unit, x) for x in (v, *among)]
    return N.group(vs, sign=sign, said=said, decimals=decimals)[0]


@figtrace.recorded("values.member_range")
def member_range(unit: str | None, lo: Any, hi: Any, among: tuple[Any, ...] = ()) -> str:
    """A range's two ends as they read in the group they are shown with (`among`; figure style
    13), the unit once ('₹45.1–64.3 L'). One token in stored words, written again by a page."""
    return join_range(member(unit, lo, (hi, *among)), member(unit, hi, (lo, *among)))


_SIX = Decimal("0.000001")  # a result's stored places (detectors.base.STAT_PLACES)


def breach_group(slots: dict[str, Any], top: Any = None) -> tuple[Decimal, ...] | None:
    """A forecast breach's figures and its chart's, one group from figure style 13 (owner, 7 Dec
    2026): what came in, what was expected, its likely range, and `top`, the largest figure its
    chart draws (the periods tested on the number). The group is in lakh only while every figure
    in it is under ₹1 Cr: one at ₹1 Cr and words and chart read in crore. None for a goal,
    another unit than money, or a run sealed before.

    `top` is kept at the six places the night stores a result in: the chart reads it from its
    rows as a float, the words from the stored results, and the same figure spelt two ways
    ('11200607.36341', '11200607.363410') was two calls to figtrace, so a figure both write was
    left as text on one platform only (CI, 7 Dec 2026)."""
    if slots.get("unit") == "days" and slots.get("kind") != "goal" and _style(22):
        try:  # #541: its own four figures, whatever its chart draws
            return tuple(Decimal(str(slots[k])) for k in ("actual", "point", "lower", "upper"))
        except (KeyError, TypeError, ArithmeticError):
            return None
    if not _style(13) or slots.get("unit") != "inr" or slots.get("kind") == "goal":
        return None
    try:
        own = tuple(Decimal(str(slots[k])) for k in ("actual", "point", "lower", "upper"))
        return own if top is None else (*own, Decimal(str(top)).quantize(_SIX))
    except (KeyError, TypeError, ArithmeticError):
        return None


def breach_scale(slots: dict[str, Any], top: Any = None) -> str | None:
    """The money scale a breach's words and its chart print in ('cr', 'l', 'plain'; 'm', 'k' for
    $), figure style 13; None before, or when the breach isn't money."""
    group = breach_group(slots, top)
    if group is None or slots.get("unit") != "inr":
        return None
    return N.money_scale([N.money(x) for x in group])


def watch_unit(spec: dict[str, Any], indicator: dict[str, Any] | None) -> str | None:
    """The unit a watched indicator's value is in: a spread in days, a value in its number's."""
    ind = indicator or {}
    if ind.get("kind") == "spread":
        return "days"
    return ((spec.get("metrics") or {}).get(ind.get("metric")) or {}).get("unit")


@figtrace.recorded("values.watch_text")
def watch_text(v: Any, kind: str | None, unit: str | None) -> str:
    """A watched indicator's value in stored words (the brief's Watching line, the outlook): in
    its number's unit from figure style 9; a run sealed before wrote it without the unit."""
    if _style(9):
        return indicator_text(v, kind, unit)
    return indicator_text(v, kind)


_DAY_TAIL = re.compile(r"(.*?\d)\s?d")


def day_words(value: Any) -> str:
    """A figure `text` wrote in days, with its unit in words for a sentence or a preview cell
    ("45.6 d" → "45.6 days", "1 d" → "1 day", 0.43.3); every other text as it is."""
    v = str(value or "")
    m = _DAY_TAIL.fullmatch(v)
    if m is None:
        return v
    return f"{m.group(1)} {'day' if m.group(1).strip() in ('1', '1.0') else 'days'}"


# --- words that carry meaning (0.48 F3, owner 4 Dec 2026) ---------------------------------------

# A word or phrase that says what a number did or where it stands is computed, the same on every
# page, as a figure is: written by `word(key)`, kept in stored words as a `{word:key}` token and
# written again from this table at display. A model never changes, drops or adds one
# (`othor.ai.slots`).
figtrace.WORDS.update(
    {
        "usual.within": "within its usual range",
        "usual.below": "below its usual range",
        "usual.above": "above its usual range",
        # the short side for a second number in one sentence (brief rules 19)
        "usual.below.short": "below",
        "usual.above.short": "above",
        "goal.off": "Off track",
        "goal.risk": "At risk",
        "goal.ok": "On track",  # #319: the word every page shows (was "On course" here)
        "goal.wide": "On course, wide range",
        "good_news": "good news",
        "unchanged": "unchanged",
    }
)


@figtrace.recorded("word")
def word(key: str) -> str:
    """A meaning word by its key, as every page says it today."""
    return figtrace.WORDS[key]


def bare_word(key: str) -> str:
    """A meaning word from the same table, not kept as a token: for a word that is a plain
    English word on its own ("above", "below", the short side, brief rules 19), which stored
    words would otherwise mark wherever it is written ("alert above 8", "72% above its
    forecast"); its sentence keeps it as text."""
    return figtrace.WORDS[key]


def goal_tag(tone: str | None, wide: bool = False) -> str:
    """A goal's tag by its computed tone (`off`, `risk`, `ok`; `wide` for a likely figure that
    reaches the target with a range that crosses it), the one word every page shows (#319)."""
    if wide:
        return figtrace.WORDS["goal.wide"]
    return figtrace.WORDS[{"off": "goal.off", "risk": "goal.risk"}.get(str(tone), "goal.ok")]
