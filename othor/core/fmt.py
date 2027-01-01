# SPDX-License-Identifier: Apache-2.0
"""Number, money and date formatting: the one formatter every renderer and template uses.

Money is in the company's currency (M15.6): INR in lakh/crore with Indian grouping ("₹4.62 Cr",
"₹18 L", "₹41.6", 12,34,567), or USD in thousands/millions with thousands grouping ("$1.2M",
"$45K", 1,234,567). The style is set per render like the display zone (`set_money_style`): a page,
an email, a night's run (from its spec), so a run and its replay write the same text. Negative
numbers use a true minus sign (U+2212). Rounding is half-even on Decimal, so the same value always
prints the same way (non-negotiable 2).
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

MINUS = "−"
LAKH = Decimal(100_000)
CRORE = Decimal(10_000_000)
THOUSAND = Decimal(1_000)
MILLION = Decimal(1_000_000)
BILLION = Decimal(1_000_000_000)
Number = int | float | Decimal

# --- the company's currency (M15.6) ------------------------------------------------------------
CURRENCIES = ("INR", "USD")
SYMBOL = {"INR": "₹", "USD": "$"}
_MONEY: ContextVar[str | None] = ContextVar("othor_money", default=None)
# a web request's company currency: one holder per request (set by the middleware), filled when the
# company is known (the sign-in check runs in a worker thread with its own copy of the context, so
# a plain value set there would never reach the route; the holder is shared)
_REQUEST: ContextVar[list[str | None] | None] = ContextVar("othor_request_money", default=None)
# 0.42 (#171): an amount under 100 (a ₹ rate: freight per litre, cost per km) keeps three
# significant figures ('₹3.62', '₹45.3'), not whole rupees ('₹4'). A run sealed before writes as
# it did: `othor.briefs.values.figure_style` turns this off for figure style 2 and before
_SMALL_FIGURES: ContextVar[bool] = ContextVar("othor_small_figures", default=True)


# 0.42 (#173): a ratio is a share (a percent) only while its values stay within 0–1 (#138); above
# that it is a multiple ('2.9×'). Off (figure style 2 and before): a ratio is always a share
_MULTIPLES: ContextVar[bool] = ContextVar("othor_ratio_multiples", default=True)


# 0.42 (figure style 3): clearer finding words. Two values side by side that differ but round to
# the same text get one more decimal (never "from 4.1 days to 4.1 days"), and a finding's money per
# month says the year its rank uses beside it ("₹1.5 L / month · ₹18 L a year"). Off (figure
# style 2 and before): the words of a run sealed before, so it replays byte for byte
_CLEARER: ContextVar[bool] = ContextVar("othor_clearer_words", default=True)


@contextmanager
def clearer_words(on: bool) -> Iterator[None]:
    """Whether finding words take 0.42's clearer forms; off replays a run sealed before."""
    token = _CLEARER.set(bool(on))
    try:
        yield
    finally:
        _CLEARER.reset(token)


def clearer() -> bool:
    return _CLEARER.get()


# figure style 22 (0.61.19, #541): a figure under 10 days keeps its part of a day ("4.5 d against
# the 4 d expected", never "4 d against the 4 d expected"); off replays a run sealed before
_DAY_PARTS: ContextVar[bool] = ContextVar("othor_day_parts", default=True)


@contextmanager
def day_parts(on: bool) -> Iterator[None]:
    """Whether days under 10 keep one decimal (#541); off replays a run sealed before."""
    token = _DAY_PARTS.set(bool(on))
    try:
        yield
    finally:
        _DAY_PARTS.reset(token)


def day_places(*days: Decimal) -> int:
    """The decimals figures in days shown together take: one while every one is under 10 days
    and one of them has a part of a day, else none (DSO stays '46 d')."""
    if not _DAY_PARTS.get() or not days or max(abs(d) for d in days) >= 10:
        return 0
    return 0 if all(d == d.to_integral_value() for d in days) else 1


_UNITS: ContextVar[bool] = ContextVar("othor_units_said", default=True)


@contextmanager
def units_said(on: bool) -> Iterator[None]:
    """Figure style 7 (0.43.5, the 100-night run of 2 Dec): a chart's values carry their unit,
    metres chart whole ("1,00,034 m", never lakh with no unit) and a rupee rate charts in rupees.
    Off replays a run sealed before."""
    token = _UNITS.set(bool(on))
    try:
        yield
    finally:
        _UNITS.reset(token)


def said_units() -> bool:
    return _UNITS.get()


# 0.49.3 (#294, figure style 11): a figure whose decimals are all zeros drops them ("14%", never
# "14.0%"; "4 days", never "4.0 days"), the one rule for the sentence formatter, a finding chart's
# labels and a chart's axis. Off (figure style 10 and before): a run sealed before replays so.
_NO_ZEROS: ContextVar[bool] = ContextVar("othor_no_trailing_zeros", default=True)
_ZEROS = re.compile(r"(?<![\d.])(\d[\d,]*)\.0+(?!\d|\.\d)")


@contextmanager
def no_trailing_zeros(on: bool) -> Iterator[None]:
    """Whether a figure's all-zero decimals are dropped (#294); off replays a run sealed before."""
    token = _NO_ZEROS.set(bool(on))
    try:
        yield
    finally:
        _NO_ZEROS.reset(token)


def trimmed(text: str) -> str:
    """A written figure without all-zero decimals ('14.0%' → '14%', '4.00 d' → '4 d', '2.0×' →
    '2×'); '8.40%' and '14.5%' as they are. Figure style 10 and before: as written."""
    return _ZEROS.sub(r"\1", text) if _NO_ZEROS.get() else text


@contextmanager
def multiples(on: bool) -> Iterator[None]:
    """Whether a ratio above 1 reads as a multiple (#173); off replays a run sealed before."""
    token = _MULTIPLES.set(bool(on))
    try:
        yield
    finally:
        _MULTIPLES.reset(token)


def is_share(unit: str | None, *values: Number | None) -> bool:
    """Whether figures in `unit` read as a share (a percent; a change in points): a percent
    always; a ratio only while every value given stays within 0–1, else it is a multiple (2.9×,
    #173). The one rule for the tile, a mover, the Digest, What's ahead, Sweep and the charts."""
    if unit == "percent":
        return True
    if unit != "ratio":
        return False
    if not _MULTIPLES.get():
        return True
    return all(0 <= _dec(v) <= 1 for v in values if v is not None)


def times(value: Number, *, decimals: int = 1, sign: bool = False) -> str:
    """A multiple: '2.9×' (a ratio above 1, #173)."""
    return num(value, decimals=decimals, sign=sign) + "×"


@contextmanager
def small_figures(on: bool) -> Iterator[None]:
    """Whether amounts under 100 keep three significant figures (#171); off replays the
    whole-rupee words of a run sealed before."""
    token = _SMALL_FIGURES.set(bool(on))
    try:
        yield
    finally:
        _SMALL_FIGURES.reset(token)


def _ok(currency: str | None) -> str:
    return currency if currency in SYMBOL else "INR"


def set_money_style(currency: str | None) -> None:
    """Set the company's currency for the rest of this render (a page, an alert)."""
    _MONEY.set(_ok(currency))


@contextmanager
def money_style(currency: str | None) -> Iterator[None]:
    """The currency inside a block: a night's run and its replay (from the spec), an email."""
    token = _MONEY.set(_ok(currency))
    try:
        yield
    finally:
        _MONEY.reset(token)


def request_holder() -> Any:
    """For the web middleware: a fresh holder for this request, and no explicit currency left over
    from whatever ran before in this context (reset together with the token)."""
    return (
        _REQUEST.set([None]),
        _MONEY.set(None),
        _REQUEST_CHART.set([None]),
        _CHART.set(None),
        _REQUEST_TZ.set([None]),
        _DISPLAY_TZ.set(None),
        _REQUEST_NOW.set([None]),
        _DISPLAY_NOW.set(None),
    )


def end_request(token: Any) -> None:
    box, money, cbox, chart, tbox, tz, nbox, now = token
    _DISPLAY_NOW.reset(now)
    _REQUEST_NOW.reset(nbox)
    _DISPLAY_TZ.reset(tz)
    _REQUEST_TZ.reset(tbox)
    _CHART.reset(chart)
    _REQUEST_CHART.reset(cbox)
    _MONEY.reset(money)
    _REQUEST.reset(box)


def set_request_currency(currency: str | None) -> None:
    """The company of this request is known (the sign-in check): its currency for the route."""
    box = _REQUEST.get()
    if box is not None:
        box[0] = _ok(currency)


def set_request_company(company: Any) -> None:
    """The company of this request is known (its site, or the sign-in check): its currency, chart
    choices and time zone for every render in the request, a partial as much as a full page
    (#125: an in-place redraw formatted its times in India time)."""
    set_request_currency(getattr(company, "currency", None))
    set_request_chart(company)
    set_request_tz(getattr(company, "timezone", None))


# --- how charts are drawn (v0.25 M25.1, owner 18 Nov 2026) --------------------------------------
# Settings › Charts: smooth lines (on by default) and values on lines (Key points by default). A
# render-time choice, like the currency: never in a chart's spec, so stored specs and results
# keep their bytes (non-negotiable 2). `hover` is off for pictures (PNG): a tooltip needs a page.


@dataclass(frozen=True)
class ChartStyle:
    smooth: bool = True
    values: str = "key"  # "key" (last, highest, lowest, a finding's own) or "off"
    hover: bool = True


_CHART: ContextVar[ChartStyle | None] = ContextVar("othor_chart", default=None)
_REQUEST_CHART: ContextVar[list[ChartStyle | None] | None] = ContextVar(
    "othor_request_chart", default=None
)


def style_of(company: Any) -> ChartStyle:
    """A company's chart choices (defaults when it has none, or none is known)."""
    smooth = getattr(company, "chart_smooth", True)
    values = getattr(company, "chart_values", "key")
    return ChartStyle(
        smooth=True if smooth is None else bool(smooth),
        values=values if values in ("key", "off") else "key",
    )


def set_chart_style(style: ChartStyle) -> None:
    _CHART.set(style)


@contextmanager
def chart_style(style: ChartStyle) -> Iterator[None]:
    """The chart choices inside a block: an email, a PDF, a picture."""
    token = _CHART.set(style)
    try:
        yield
    finally:
        _CHART.reset(token)


def set_request_chart(company: Any) -> None:
    box = _REQUEST_CHART.get()
    if box is not None:
        box[0] = style_of(company)


def charts() -> ChartStyle:
    """How the current render draws charts."""
    explicit = _CHART.get()
    if explicit is not None:
        return explicit
    box = _REQUEST_CHART.get()
    return box[0] if box and box[0] else ChartStyle()


def currency() -> str:
    """The currency of the current render: "INR" or "USD"."""
    explicit = _MONEY.get()
    if explicit is not None:
        return explicit
    box = _REQUEST.get()
    return box[0] if box and box[0] else "INR"


def is_usd() -> bool:
    return currency() == "USD"


def _dec(v: Number) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _round(v: Decimal, decimals: int) -> Decimal:
    return v.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_EVEN)


def _group_indian(digits: str) -> str:
    """'128400' -> '1,28,400' (last three, then pairs)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    pairs: list[str] = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *pairs, tail]) if head else ",".join([*pairs, tail])


def _group_thousands(digits: str) -> str:
    """'1234567' -> '1,234,567'."""
    return f"{int(digits):,}" if digits else digits


def _group(digits: str) -> str:
    """The company's grouping: Indian for INR, thousands for USD (it follows the currency)."""
    return _group_thousands(digits) if is_usd() else _group_indian(digits)


def _plain(v: Decimal, decimals: int | None) -> str:
    """Grouped magnitude; decimals=None keeps up to 1 and drops a trailing '.0'."""
    if decimals is None:
        r = _round(v, 1)
        s = f"{r:f}"
        if s.endswith(".0"):
            s = s[:-2]
    else:
        s = f"{_round(v, decimals):f}"
    whole, _, frac = s.partition(".")
    return _group(whole) + (f".{frac}" if frac else "")


def _signed(text: str, negative: bool, zero: bool, sign: bool) -> str:
    if negative:
        return MINUS + text
    if sign and not zero:
        return "+" + text
    return text


def inr(
    value: Number,
    *,
    unit: Literal["auto", "cr", "l", "plain", "b", "m", "k"] = "auto",
    decimals: int | None = None,
    sign: bool = False,
) -> str:
    """Money in the company's currency (the name is v0.1's; it is the one money formatter).
    INR: "cr" / "l" / "plain"; USD: "b" / "m" / "k" / "plain" ("cr" and "l" read as "m" and "k",
    the big and the small unit)."""
    v = _dec(value)
    mag = abs(v)
    sym = SYMBOL[currency()]
    if is_usd():
        unit = {"cr": "m", "l": "k"}.get(unit, unit)  # type: ignore[assignment]
        if unit == "auto":
            unit = (
                "b"
                if mag >= BILLION
                else "m"
                if mag >= MILLION
                else "k"
                if mag >= THOUSAND
                else "plain"
            )
        div, suffix = {"b": (BILLION, "B"), "m": (MILLION, "M"), "k": (THOUSAND, "K")}.get(
            unit, (Decimal(1), "")
        )
        scaled = mag / div
    else:
        if unit == "auto":
            unit = "cr" if mag >= CRORE else "l" if mag >= LAKH else "plain"
        if unit == "cr":
            if decimals is None:  # ₹12,345 Cr, not ₹12,345.00 Cr (M11a)
                decimals = 0 if mag >= 1000 * CRORE else 2
            scaled, suffix = mag / CRORE, " Cr"
        elif unit == "l":
            scaled, suffix = mag / LAKH, " L"
        else:
            scaled, suffix = mag, ""
    body = _plain(scaled, decimals) + suffix
    shown = _round(scaled, 1 if decimals is None else decimals)
    if shown == 0 and mag != 0:
        # a value that isn't zero never prints as ₹0 (M11a): "<₹0.1", "<₹0.01 Cr"
        step = Decimal(1).scaleb(-(1 if decimals is None else decimals))
        return _signed("<" + sym + f"{step:f}" + suffix, v < 0, False, False)
    zero = mag == 0 or shown == 0
    return _signed(sym + body, v < 0 and not zero, zero, sign)


def _sig3(scaled: Decimal) -> int:
    """Decimals for three significant figures of a value already in its unit (≥ 1 but small
    whole-unit amounts): 4.62, 45.3, 453, 4,530."""
    return 2 if scaled < 10 else 1 if scaled < 100 else 0


def money(value: Number, *, sign: bool = False) -> str:
    """The one money rule (owner, 21 Nov 2026): three significant figures, the unit chosen by
    size and moved up when rounding reaches the next one; INR in crore, lakh or whole rupees,
    USD in billions, millions, thousands or whole dollars. Trailing zeros are dropped
    ("₹9.8 L", "₹60 Cr", "$58K"), so a figure never reads with false precision or as ₹0 Cr."""
    v = _dec(value)
    mag = abs(v)
    sym = SYMBOL[currency()]
    if mag == 0:
        return sym + "0"
    if is_usd():
        units = [(BILLION, "B"), (MILLION, "M"), (THOUSAND, "K")]
    else:
        units = [(CRORE, " Cr"), (LAKH, " L")]
    div, suffix = Decimal(1), ""
    for size, mark in units:
        if mag >= size:
            div, suffix = size, mark
            break
    scaled = mag / div
    # three significant figures; before #171 whole rupees or dollars from 1 (a few cents two)
    if div == 1:
        d = (_sig3(mag) if _SMALL_FIGURES.get() else 0) if mag >= 1 else 2
    else:
        d = _sig3(scaled)
    r = _round(scaled, d)
    # rounding reached the next unit up: 99.96 L is ₹1.00 Cr, $999.6K is $1.00M
    up = {" L": (CRORE, " Cr"), "K": (MILLION, "M"), "M": (BILLION, "B")}.get(suffix)
    nxt = (LAKH, " L") if (div == 1 and not is_usd()) else (THOUSAND, "K") if div == 1 else up
    if nxt is not None and r * div >= nxt[0]:
        div, suffix = nxt
        scaled = mag / div
        d = _sig3(scaled)
        r = _round(scaled, d)
    s = f"{r:f}"
    if "." in s:  # no trailing zeros: ₹9.8 L, ₹60 Cr, $58K
        s = s.rstrip("0").rstrip(".")
    whole, _, frac = s.partition(".")
    body = _group(whole) + (f".{frac}" if frac else "") + suffix
    return _signed(sym + body, v < 0, False, sign)


def money_in(value: Number, word: str = "", *, code: str | None = None) -> str:
    """Money already in a chart's unit (`word`: " Cr", " L", " M", "" …), by the one money rule's
    three significant figures, trailing zeros dropped: "₹42.7 L" on a lakh chart, "₹4.46 Cr",
    "₹7.06" (0.43.5). The unit is the chart's, never moved up: an axis and its labels agree."""
    v = _dec(value)
    sym = SYMBOL.get(code or "", currency_symbol())
    mag = abs(v)
    body = num(mag, decimals=_sig3(mag) if mag < 100 else 0)
    if "." in body:
        body = body.rstrip("0").rstrip(".")
    return f"{MINUS if v < 0 and body != '0' else ''}{sym}{body}{word}"


_UNIT_GAP = re.compile(r"(\d) (Cr|L|d)\b")


def unbroken(text: str) -> str:
    """Figures that never break across lines: the space between a figure and its short unit
    made non-breaking ("+₹4 L", "₹1.2 Cr", "45.6 d" stay whole in a narrow cell or a sentence;
    0.47.2, ABG 4 Dec); every other space as it is."""
    return _UNIT_GAP.sub("\\1\u00a0\\2", str(text))


def money_like(value: Number, ref: Number) -> str:
    """`value` in the unit `ref` is written in (a range's ends share one unit, 21 Nov 2026):
    beside '₹1.24 Cr' the low end reads '₹0.81 Cr', not '₹80.8 L'."""
    v, r = _dec(value), abs(_dec(ref))
    if is_usd():
        units = [(BILLION, "B"), (MILLION, "M"), (THOUSAND, "K")]
    else:
        units = [(CRORE, " Cr"), (LAKH, " L")]
    div, suffix = next(((s, m) for s, m in units if r >= s), (Decimal(1), ""))
    mag = abs(v)
    if div == 1 or mag >= div:
        return money(v)
    scaled = mag / div
    s = f"{_round(scaled, 2):f}".rstrip("0").rstrip(".")
    return _signed(SYMBOL[currency()] + s + suffix, v < 0, mag == 0, False)


def currency_symbol() -> str:
    """The company's currency sign: "₹" or "$" (M15.6), never written in a template."""
    return SYMBOL[currency()]


def _big() -> tuple[Decimal, str]:
    """The big unit of the company's currency: crore, or million."""
    return (MILLION, "M") if is_usd() else (CRORE, " Cr")


def inr_cr_rounded(value: Number) -> str:
    """A goal's figure with no false precision: '₹57.2 Cr', '₹60 Cr'; '$57.2M'."""
    return money(value)  # the one money rule (21 Nov 2026)


def inr_cr_band(lo: Number, hi: Number) -> str:
    """'₹55.9–58.5 Cr'; '$55.9–58.5M'; '$541–592M' (three figures at most, as the one money rule:
    whole units once the larger end reaches 100, 21 Nov 2026)."""
    div, suffix = _big()
    a, b = (_dec(v) / div for v in (lo, hi))
    d = 0 if max(abs(a), abs(b)) >= 100 else 1
    x, y = (num(v, decimals=d) for v in (a, b))
    return f"{currency_symbol()}{x}–{y}{suffix}"


def inr_plain(value: Number, *, decimals: int | None = None) -> str:
    """A small rupee amount as is, e.g. a rate per metre: '₹52.9', '₹42', '₹1,834', '₹3.62'; a
    negative one '−₹69.5'. Default: three significant figures (#171: two decimals below 10, one
    below 100, whole from 100), no trailing zeros; before #171 one decimal below 100."""
    v = _dec(value)
    small = _SMALL_FIGURES.get()
    whole = _sig3(abs(v)) if small else (0 if abs(v) >= 100 else 1)
    d = decimals if decimals is not None else whole
    body = num(abs(v), decimals=d)
    if decimals is None and "." in body and (small or body.endswith(".0")):
        body = body.rstrip("0").rstrip(".")
    text = f"{currency_symbol()}{body}"
    return f"{MINUS}{text}" if v < 0 and _round(abs(v), d) != 0 else text


def inr_plain_band(lo: Number, hi: Number, *, decimals: int = 1) -> str:
    return f"{currency_symbol()}{num(lo, decimals=decimals)}–{num(hi, decimals=decimals)}"


def num(value: Number, *, decimals: int = 0, sign: bool = False) -> str:
    v = _dec(value)
    r = _round(abs(v), decimals)
    return _signed(_plain(r, decimals), v < 0 and r != 0, r == 0, sign)


def count_short(value: Number) -> str:
    """A count in short: 950, 12.4k, 100k, 1.3M (the AI usage card's tokens; never money)."""
    v = abs(_dec(value))
    # millions start at 999,500, where thousands would round to "1,000k"
    for start, size, mark in ((999_500, MILLION, "M"), (1_000, THOUSAND, "k")):
        if v >= start:
            n = v / size
            return (
                _plain(_round(n, 0 if n >= 100 else 1), 0 if n >= 100 else 1).removesuffix(".0")
                + mark
            )
    return num(v)


def pct(fraction: Number, *, decimals: int = 0, sign: bool = False) -> str:
    return num(_dec(fraction) * 100, decimals=decimals, sign=sign) + "%"


def days(value: Number, *, decimals: int = 1) -> str:
    return num(value, decimals=decimals) + " d"


def hours(value: Number, *, decimals: int = 1) -> str:
    """A duration in hours, the way days are written: '5.4 h' (#146)."""
    return num(value, decimals=decimals) + " h"


def ms(value: Number, *, decimals: int = 0) -> str:
    """A duration in milliseconds: '102 ms' (a no-break space: the unit never wraps alone)."""
    return num(value, decimals=decimals) + "\u00a0ms"


def seconds(value: Number, *, decimals: int = 1) -> str:
    """A duration in seconds: '13.1 s' (a no-break space)."""
    return num(value, decimals=decimals) + "\u00a0s"


def date_short(d: dt.date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def day_month(d: dt.date) -> str:
    return f"{d.day} {d:%b}"


def day_month_year(d: dt.date) -> str:
    """10 Nov 2026: a date that may be from another year (What's new on the website)."""
    return f"{d.day} {d:%b %Y}"


def month_year(d: dt.date) -> str:
    """Oct 2026."""
    return f"{d:%b %Y}"


def day_range(a: dt.date, b: dt.date) -> str:
    """23–27 Oct; 30 Sep – 2 Oct; a single day when they're the same."""
    if a == b:
        return day_month(a)
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}–{day_month(b)}"
    return f"{day_month(a)} – {day_month(b)}"


def time_hm(t: dt.time | str, *, seconds: bool = False) -> str:
    """A time of day in the 12-hour form (owner, 16 Nov 2026): '6:00 AM', '2:05 PM',
    '12:00 PM' at noon; with seconds, '6:00:05 AM'. A stored 'HH:MM' reads the same."""
    if isinstance(t, str):
        t = dt.time.fromisoformat(t)
    h = t.hour % 12 or 12
    sec = f":{t.second:02d}" if seconds else ""
    return f"{h}:{t.minute:02d}{sec} {'AM' if t.hour < 12 else 'PM'}"


# --- clock times with their zone (M12b) -----------------------------------------------------------
# Every time of day a person reads goes through clock(): "6:00 AM IST" (12-hour from 16 Nov
# 2026). The zone it's shown in is the display zone of the current render: the company's today
# (set per page and per email); the viewer's or recipient's from v0.15, by changing only where it
# is set, not the templates.
_DEFAULT_TZ = "Asia/Kolkata"
_DISPLAY_TZ: ContextVar[str | None] = ContextVar("othor_display_tz", default=None)
# a web request's company zone: one holder per request (set by the middleware), filled when the
# company is known, like the currency (#125): the sign-in check runs in a worker thread with its
# own copy of the context, so only a shared holder reaches the route's partial
_REQUEST_TZ: ContextVar[list[str | None] | None] = ContextVar("othor_request_tz", default=None)


def set_request_tz(tz: str | None) -> None:
    box = _REQUEST_TZ.get()
    if box is not None:
        box[0] = tz or None


def _zone() -> str:
    """The display zone of the current render: an explicit one (a page, an email), else the
    request's company's, else India."""
    explicit = _DISPLAY_TZ.get()
    if explicit:
        return explicit
    box = _REQUEST_TZ.get()
    return (box[0] if box and box[0] else None) or _DEFAULT_TZ


def display_zone() -> str:
    """The display zone of the current render (`_zone`), for code outside this module."""
    return _zone()


def set_display_tz(tz: str | None) -> None:
    """Set the zone for the rest of this render (a request's thread, an email's build)."""
    _DISPLAY_TZ.set(tz or _DEFAULT_TZ)


@contextmanager
def display_tz(tz: str | None) -> Iterator[None]:
    token = _DISPLAY_TZ.set(tz or _DEFAULT_TZ)
    try:
        yield
    finally:
        _DISPLAY_TZ.reset(token)


# whose "now" names a time of day's season (#216, 30 Nov 2026): the request's clock (the app's,
# pinned on a sample night or a frozen demo), else an explicit one, else the machine's; a shared
# holder per request like the zone, so a render in another thread's context still reads it
_REQUEST_NOW: ContextVar[list[Callable[[], dt.datetime] | None] | None] = ContextVar(
    "othor_request_now", default=None
)
_DISPLAY_NOW: ContextVar[Callable[[], dt.datetime] | None] = ContextVar(
    "othor_display_now", default=None
)


def set_request_now(now: Callable[[], dt.datetime] | None) -> None:
    box = _REQUEST_NOW.get()
    if box is not None:
        box[0] = now


@contextmanager
def display_now(now: Callable[[], dt.datetime] | None) -> Iterator[None]:
    token = _DISPLAY_NOW.set(now)
    try:
        yield
    finally:
        _DISPLAY_NOW.reset(token)


def _today(zone: str) -> dt.date:
    """Today in `zone` by the render's clock: an explicit one, else the request's, else the
    machine's."""
    box = _REQUEST_NOW.get()
    now = _DISPLAY_NOW.get() or (box[0] if box and box[0] else None)
    t = now() if now is not None else dt.datetime.now(dt.UTC)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.UTC)
    return t.astimezone(ZoneInfo(zone)).date()


def render_key() -> tuple[Any, ...]:
    """Everything this formatter reads besides its arguments, as the render stands now: the
    currency, the chart style, the switches figure styles set, the display zone and its day. A
    result written through the formatter and kept across requests is keyed by it (0.61, speed),
    so a change of any of them writes it again."""
    zone = _zone()
    return (
        currency(),
        repr(charts()),
        _SMALL_FIGURES.get(),
        _MULTIPLES.get(),
        _CLEARER.get(),
        _UNITS.get(),
        _NO_ZEROS.get(),
        zone,
        _today(zone),
    )


def tz_abbr(tz: str | None = None, on: dt.date | None = None) -> str:
    """'IST' for Asia/Kolkata, 'EST' / 'EDT' for New York by the date (today's when not given);
    'UTC+04' where the zone has no letters."""
    name_ = tz or _zone()
    zone = ZoneInfo(name_)
    day = on or _today(name_)  # today's by the render's clock (#216)
    name = dt.datetime(day.year, day.month, day.day, 12, tzinfo=zone).tzname() or ""
    return f"UTC{name}" if name[:1] in "+-" else name


def local(t: dt.datetime) -> dt.datetime:
    """A stored time (UTC; naive means UTC) in the display zone, for its date and time of day."""
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.UTC)
    return t.astimezone(ZoneInfo(_zone()))


def clock(
    t: dt.time | dt.datetime | str | None, *, seconds: bool = False, on: dt.date | None = None
) -> str:
    """A time of day with its zone, 12-hour (owner, 16 Nov 2026): '6:00 AM IST'. A naive time
    or 'HH:MM' string is already in the display zone (a company's run and brief times); an aware
    datetime is converted to it. `on` names a time of day's date when it is known."""
    if t is None or t == "":
        return ""
    zone = _zone()
    # a time of day ("06:00") is labelled with its date's abbreviation in its zone, else today's
    # by the render's clock (#216): EDT in July, EST in January (M15.6); display only, the night
    # never writes clock times
    on = on or _today(zone)
    if isinstance(t, dt.datetime):
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.UTC)
        local = t.astimezone(ZoneInfo(zone))
        on, t = local.date(), local.time()
    if isinstance(t, str):
        t = dt.time.fromisoformat(t)
    return f"{time_hm(t, seconds=seconds)} {tz_abbr(zone, on)}"


def said_at(t: dt.datetime, now: dt.datetime | None = None) -> str:
    """When a chat reply was written (owner, 19 Nov 2026): 'Today, 8:30 PM IST',
    'Yesterday, 6:01 PM IST', '17 Nov, 6:01 PM IST', with the year when it isn't this year."""
    when = local(t)
    today = local(now or dt.datetime.now(dt.UTC)).date()
    d = when.date()
    if d == today:
        day = "Today"
    elif d == today - dt.timedelta(days=1):
        day = "Yesterday"
    elif d.year == today.year:
        day = day_month(d)
    else:
        day = day_month_year(d)
    return f"{day}, {clock(t)}"


def run_no(number: int | str) -> str:
    """A run's number as every page writes it: "#0003" (four digits; #312)."""
    return f"#{int(number):04d}"


def code(value: int | str) -> str:
    s = f"{int(value):06d}" if isinstance(value, int) else value
    return f"{s[:3]} {s[3:]}"


# --- a name inside a sentence -----------------------------------------------------------------


def lower_first(name: str) -> str:
    """A name inside a sentence: "Revenue" → "revenue", its first letter lower-cased, unless its
    first word is an abbreviation or a formula: a capital after the first letter (DSO, GST, A/R,
    TiO2) or a digit (B2B, Q3). A paint maker's demo, 25 Nov 2026: "tiO2 stock"."""
    words = name.split()
    if not words:
        return name
    w = words[0]
    if any(c.isupper() or c.isdigit() for c in w[1:]) or w[:1].isdigit():
        return name
    return name[:1].lower() + name[1:]


def upper_first(text: str) -> str:
    """A sentence that opens with a computed name (#175, 27 Nov 2026: "small's share of gross
    went from …"): its first letter upper-cased, unless the first word already mixes cases on
    purpose (iPhone, eBay, tiO2 as typed): a capital after the first letter is kept as it is."""
    if not text:
        return text
    w = text.split()[0] if text.split() else ""
    if any(c.isupper() for c in w[1:]):
        return text
    return text[:1].upper() + text[1:]


_SAME = {"series", "species", "status", "data", "news", "analysis", "basis", "gas", "bus"}


def singular(noun: str) -> str:
    """One of a table's or an entity's things in plain English (#185, 28 Nov 2026: "policies"
    printed as "policie"): -ies → -y, -sses/-xes/-ches/-shes/-zes → drop -es, -s → drop it; a word
    that is the same either way (series, status, data) or doesn't end in s stays as it is."""
    low = noun.lower()
    if low in _SAME or low.endswith(("ss", "us", "is")) or not low.endswith("s"):
        return noun
    if low.endswith("ies") and len(low) > 4:
        return noun[:-3] + ("Y" if noun[-3].isupper() else "y")
    if low.endswith(("sses", "xes", "ches", "shes", "zes")):
        return noun[:-2]
    return noun[:-1]


def possessive(name: str) -> str:
    """A name that owns something (#187: "Ravira Exports’s orders"): a plural-looking last word
    in lower case (Exports, Sales) takes the apostrophe alone; anything else takes ’s (Surat’s,
    an abbreviation BOS’s)."""
    last = name.split()[-1] if name.split() else name
    if last.endswith("s") and not last.isupper() and len(last) > 1:
        return f"{name}’"
    return f"{name}’s"


def plural(noun: str) -> str:
    """More than one in plain English ("policy" → "policies", never "policys"): consonant + y →
    -ies; s, x, z, ch, sh → -es; else -s."""
    low = noun.lower()
    if low.endswith("y") and len(low) > 1 and low[-2] not in "aeiou":
        return noun[:-1] + "ies"
    if low.endswith(("s", "x", "z", "ch", "sh")):
        return noun + "es"
    return noun + "s"


# A finding's change tag as the owner reads it (owner, 30 Nov 2026: "Back again"). The stored tag
# stays "Came back" (findings.CAME_BACK, sealed in every run), so runs replay byte for byte; only
# what's shown changes.
_CHANGE_WORDS = {"Came back": "Back again"}


# A finding's state as the owner reads it (Home review #13, owner 7 Dec 2026), one set of words
# for the app's tags, the brief email and its text part (#362: the email still said "Measured"
# and "Assessed"). The exact term stays behind the word (a tag's title, the (i)).
_STATE_WORDS = {
    "measured": ("Fact", "Measured"),
    "not_determinable": ("Unclear", "Not determinable"),
    "needs_confirmation": ("Check this", "Needs confirmation"),
}
_LIKELY = {"High": "Very likely", "Medium": "Likely", "Low": "Possible"}


def state_word(state: str | None, confidence: str | None = None) -> str:
    """'Fact', 'Very likely' / 'Likely' / 'Possible', 'Check this', 'Unclear'; '' for no state."""
    if state == "assessed":
        return _LIKELY.get(str(confidence or "").capitalize(), "Likely")
    return _STATE_WORDS.get(str(state or ""), ("", ""))[0]


def state_term(state: str | None, confidence: str | None = None) -> str:
    """The exact term behind the word: 'Measured', 'Assessed · High'."""
    if state == "assessed":
        return "Assessed" + (f" · {str(confidence).capitalize()}" if confidence else "")
    return _STATE_WORDS.get(str(state or ""), ("", ""))[1]


def change_word(tag: str | None) -> str:
    return _CHANGE_WORDS.get(str(tag or ""), str(tag or ""))
