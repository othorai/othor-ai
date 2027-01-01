# SPDX-License-Identifier: Apache-2.0
"""Typed numbers (0.52 "Typed numbers", owner 6 Dec 2026): the one way a figure is printed.

A figure travels as a `Value`: its amount and its kind (money in the company's currency, a count,
a percent, percentage points, a ratio, a multiple, days, hours, a quantity in its unit, a rate per
unit, a duration). The kind comes once, from the Business Model number (`N.of`, `N.of_metric`);
the currency comes from the company setting (`fmt.currency()`), never from the call, and with it
the Indian or western grouping.

- `N.show(value)` prints one value;
- `N.group([value, low, high])` prints a group (a value with its range, a "from → to", a chart's
  axis or its bars) in one scale (crore or lakh, M or K) and one number of decimals; `N.show_range`
  writes a value and its range ('₹0.99 Cr', '₹0.86–1.12 Cr');
- one rule drops all-zero decimals ('14%', never '14.0%'; '₹1 Cr' beside '₹1.10 Cr').

Nothing else prints a number: `tests/guards/test_one_formatter.py` fails on a number function of
`fmt` called outside the formatter modules (this one, `fmt`, `othor/briefs/values.py`), and
`show` refuses a bare float. `show` keeps every older function's output exactly (the call sites
moved behind it print what they printed), so a run sealed before replays byte for byte (rule 2).

Pure and in the bottom layer: it imports `fmt` only.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from othor.core import fmt

KINDS = (
    "money",  # in the company's currency
    "count",  # things counted: whole unless asked
    "number",  # a plain number whose kind its caller doesn't know (an index, a score)
    "percent",  # a fraction shown as a percent (0.38 → 38%)
    "points",  # a change of a percent, in percentage points (0.02 → +2 points)
    "ratio",  # a share while within 0–1, a multiple above (#173)
    "multiple",  # a ratio known to be a multiple (2.9×)
    "days",
    "hours",
    "quantity",  # an amount in a unit of its own (`per`: "m" for metres)
    "rate",  # money per unit (`per`: "metre")
    "duration",  # a system's time (`per`: "ms" or "s"), never a business number
)

# the Business Model's units (`othor.ontology.types.Unit`) to kinds
_OF_UNIT: dict[str, tuple[str, str | None]] = {
    "inr": ("money", None),
    "inr_per_metre": ("rate", "metre"),
    "percent": ("percent", None),
    "ratio": ("ratio", None),
    "days": ("days", None),
    "hours": ("hours", None),
    "metres": ("quantity", "m"),
    "count": ("count", None),
}


_SPEC = re.compile(r"(\+)?(?:\.(\d))?")


@dataclass(frozen=True)
class Value:
    """A figure: its amount, its kind and, for money, the company's currency."""

    amount: Decimal
    kind: str
    per: str | None = None
    currency: str = field(default_factory=fmt.currency)

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"not a kind of number: {self.kind}")

    def __format__(self, spec: str) -> str:
        """In an f-string a value prints itself by `N.show`: f"{N.count(n)} tests"; the spec
        asks for a sign and decimals as `show` does: f"{N.percent(x):+.1}" is
        `N.show(N.percent(x), sign=True, decimals=1)`."""
        m = _SPEC.fullmatch(spec)
        if m is None:
            raise ValueError(f"not a figure spec: {spec!r}")
        decimals = int(m.group(2)) if m.group(2) else None
        return N.show(self, sign=bool(m.group(1)), decimals=decimals)


def _value(kind: str, x: Any, per: str | None = None) -> Value:
    if isinstance(x, Value):
        raise TypeError("already a typed value")
    return Value(fmt._dec(x), kind, per)


class N:
    """Typed values and the one way to print them (`from othor.core.numbers import N`)."""

    # --- making a value --------------------------------------------------------------------
    @staticmethod
    def money(x: Any) -> Value:
        return _value("money", x)

    @staticmethod
    def count(x: Any) -> Value:
        return _value("count", x)

    @staticmethod
    def number(x: Any) -> Value:
        return _value("number", x)

    @staticmethod
    def percent(fraction: Any) -> Value:
        return _value("percent", fraction)

    @staticmethod
    def points(fraction: Any) -> Value:
        return _value("points", fraction)

    @staticmethod
    def ratio(x: Any) -> Value:
        return _value("ratio", x)

    @staticmethod
    def multiple(x: Any) -> Value:
        return _value("multiple", x)

    @staticmethod
    def days(x: Any) -> Value:
        return _value("days", x)

    @staticmethod
    def hours(x: Any) -> Value:
        return _value("hours", x)

    @staticmethod
    def quantity(x: Any, per: str) -> Value:
        return _value("quantity", x, per)

    @staticmethod
    def rate(x: Any, *, per: str) -> Value:
        return _value("rate", x, per)

    @staticmethod
    def duration(x: Any, per: str) -> Value:
        if per not in ("ms", "s"):
            raise ValueError(per)
        return _value("duration", x, per)

    @staticmethod
    def of(unit: str | None, x: Any) -> Value:
        """A value of a Business Model number's unit ('inr', 'days', …); a unit it doesn't know
        is a plain number."""
        kind, per = _OF_UNIT.get(str(unit or ""), ("number", None))
        return _value(kind, x, per)

    @staticmethod
    def of_metric(spec: Mapping[str, Any] | None, metric: str | None, x: Any) -> Value:
        """A value of a Business Model number, its kind from the number's unit in the spec."""
        m = ((spec or {}).get("metrics") or {}).get(metric or "") or {}
        return N.of(m.get("unit"), x)

    # --- printing ----------------------------------------------------------------------------
    @staticmethod
    def show(
        v: Value,
        *,
        decimals: int | None = None,
        sign: bool = False,
        scale: str | None = None,
        short: bool = False,
        like: Any = None,
    ) -> str:
        """One value in its kind.

        `decimals` and `sign` as asked; for money `scale` names an older money rule a page still
        uses ('auto', 'cr', 'l', 'plain', 'b', 'm', 'k': by fixed unit; 'as_is': a small amount
        as it is), else the one money rule; `like`: money in the unit another figure is written
        in (a range's end beside its other end); `short` a count in short ('12.4k')."""
        if not isinstance(v, Value):
            raise TypeError(f"show takes a typed value, not {type(v).__name__}")
        with fmt.money_style(v.currency):
            if like is not None and v.kind == "money":
                return fmt.money_like(v.amount, like)
            return _show(v, decimals, sign, scale, short)

    @staticmethod
    def group(
        vs: Sequence[Value | None],
        *,
        decimals: int | None = None,
        sign: bool = False,
        scale: str | None = None,
        exact: bool = False,
        said: bool = False,
    ) -> list[str]:
        """A group of one kind in one scale and one number of decimals, all-zero decimals
        dropped; a missing member is ''. `decimals`: the fewest to use (more only when two
        members that differ would read alike; a count stays whole); `exact`: the fewest that
        write every member exactly (a chart's axis); `scale`: the money unit the group must use
        (a chart's); `said`: units in words for a sentence ('4.3 days', '₹52.9 a metre')."""
        return _group(vs, decimals=decimals, sign=sign, scale=scale, exact=exact, said=said)

    @staticmethod
    def money_scale(vs: Sequence[Value | None]) -> str:
        """The money unit a group of money prints in (`group`'s rule: its largest member's, moved
        up when rounding reaches the next): 'cr' or 'l' (₹), 'b', 'm' or 'k' ($), else 'plain'.
        Handed to a chart (or `group(scale=…)`), the group and the chart read in one scale."""
        members = [v for v in vs if v is not None]
        if not members or any(v.kind != "money" for v in members):
            raise TypeError("a money scale is asked of a group of money")
        with fmt.money_style(members[0].currency):
            div, _word = _money_scale(max(abs(v.amount) for v in members))
            return next((key for size, _w, key in _units() if size == div), "plain")

    @staticmethod
    def show_range(v: Value | None, lo: Value, hi: Value, **kw: Any) -> tuple[str, str]:
        """A value and its range in one scale: ('₹0.99 Cr', '₹0.86–1.12 Cr'); a range whose ends
        read alike is said once ('100%')."""
        if v is None:
            a, b = _group([lo, hi], **kw)
            return "", join_range(a, b)
        x, a, b = _group([v, lo, hi], **kw)
        return x, join_range(a, b)


def _show(v: Value, decimals: int | None, sign: bool, scale: str | None, short: bool) -> str:
    a, k = v.amount, v.kind
    if k == "money":
        if scale == "as_is":
            return _signed_text(fmt.inr_plain(a, decimals=decimals), a, sign)
        if scale is not None:
            return fmt.inr(a, unit=scale, decimals=decimals, sign=sign)  # type: ignore[arg-type]
        if decimals is not None:
            return fmt.inr(a, decimals=decimals, sign=sign)
        return fmt.money(a, sign=sign)
    if k in ("count", "number"):
        if short:
            return fmt.count_short(a)
        if k == "number" and decimals is None:  # unknown kind: a part shown to one place
            d = 1 if a != a.to_integral_value() else 0
            return fmt.num(a, decimals=d, sign=sign)
        return fmt.num(a, decimals=decimals or 0, sign=sign)
    if k == "percent":
        return fmt.pct(a, decimals=decimals or 0, sign=sign)
    if k == "points":
        txt = fmt.num(abs(a) * 100, decimals=1 if decimals is None else decimals)
        txt = txt.removesuffix(".0") if decimals is None else txt
        head = "" if txt == "0" else (fmt.MINUS if a < 0 else "+")
        return f"{head}{txt} point{'' if txt == '1' else 's'}"
    if k == "ratio":
        if fmt.is_share("ratio", a):
            return fmt.pct(a, decimals=decimals or 0, sign=sign)
        return fmt.times(a, decimals=1 if decimals is None else decimals, sign=sign)
    if k == "multiple":
        return fmt.times(a, decimals=1 if decimals is None else decimals, sign=sign)
    if k == "days":
        if decimals is None:  # #541: '4.5 d' under 10 days, '46 d' from there
            return _ZEROS.sub("", fmt.num(a, decimals=fmt.day_places(a), sign=sign)) + " d"
        return fmt.num(a, decimals=decimals, sign=sign) + " d"
    if k == "hours":
        if decimals is None:  # #146: one decimal, a whole figure without '.0'
            return fmt.num(a, decimals=1, sign=sign).removesuffix(".0") + " h"
        return fmt.num(a, decimals=decimals, sign=sign) + " h"
    if k == "quantity":
        return f"{fmt.num(a, decimals=decimals or 0, sign=sign)} {v.per}"
    if k == "rate":
        return _signed_text(fmt.inr_plain(a, decimals=decimals), a, sign)
    if k == "duration":
        if v.per == "ms":
            return fmt.ms(a, decimals=decimals or 0)
        return fmt.seconds(a, decimals=1 if decimals is None else decimals)
    raise ValueError(k)


def _signed_text(text: str, a: Decimal, sign: bool) -> str:
    return "+" + text if sign and a > 0 and not text.startswith(("+", fmt.MINUS)) else text


# --- a group ----------------------------------------------------------------------------------

_INR_UNITS = ((fmt.CRORE, " Cr", "cr"), (fmt.LAKH, " L", "l"))
_USD_UNITS = ((fmt.BILLION, "B", "b"), (fmt.MILLION, "M", "m"), (fmt.THOUSAND, "K", "k"))
_NEXT = {"l": "cr", "k": "m", "m": "b", "plain_inr": "l", "plain_usd": "k"}
_ZEROS = re.compile(r"\.0+$")
_TRAIL = re.compile(r"\.(\d*?)0+(\D*)$")


def _no_trailing_zeros(s: str) -> str:
    """'₹4.50 Cr' → '₹4.5 Cr', '₹1.00 Cr' → '₹1 Cr' (the one money rule's form)."""
    return _TRAIL.sub(lambda m: (f".{m[1]}" if m[1] else "") + m[2], s)


_MOST = 4  # decimals a group never passes


def _units() -> tuple[tuple[Decimal, str, str], ...]:
    return _USD_UNITS if fmt.is_usd() else _INR_UNITS


def _scale_of(name: str) -> tuple[Decimal, str]:
    for size, word, key in _INR_UNITS + _USD_UNITS:
        if key == name:
            if fmt.is_usd():  # the big and the small unit read as millions and thousands
                size, word = {"cr": (fmt.MILLION, "M"), "l": (fmt.THOUSAND, "K")}.get(
                    name, (size, word)
                )
            return size, word
    return Decimal(1), ""


def _sig3(x: Decimal) -> int:
    """Decimals for three significant figures of the group's largest member in its unit."""
    x = abs(x)
    return 2 if x < 10 else 1 if x < 100 else 0


def _money_scale(top: Decimal) -> tuple[Decimal, str]:
    """The unit the largest member is written in by the one money rule (moved up when rounding
    reaches the next unit: 99.96 L is ₹1.00 Cr)."""
    for size, word, _key in _units():
        if top >= size:
            div, w = size, word
            break
    else:
        div, w = Decimal(1), ""
    r = fmt._round(top / div, _sig3(top / div) if div != 1 or top < 100 else 0)
    bigger = [(s, wd) for s, wd, _k in reversed(_units()) if s > div]
    if bigger and r * div >= bigger[0][0]:
        return bigger[0]
    return div, w


def _base(kind: str, top: Decimal, div: Decimal) -> int:
    if kind in ("money", "rate"):
        if div == 1 and top >= 100:
            return 0
        return _sig3(top / div)
    if kind in ("multiple", "hours"):
        return 1
    if kind == "days":  # #541; a group's zero decimals are dropped after
        return fmt.day_places(top, Decimal("0.5"))
    return 0


def _shown_amount(kind: str, v: Value) -> Decimal:
    if kind in ("percent", "points"):
        return v.amount * 100
    return v.amount


def _group(
    vs: Sequence[Value | None],
    *,
    decimals: int | None = None,
    sign: bool = False,
    scale: str | None = None,
    exact: bool = False,
    said: bool = False,
) -> list[str]:
    members = [v for v in vs if v is not None]
    for v in members:
        if not isinstance(v, Value):
            raise TypeError(f"a group takes typed values, not {type(v).__name__}")
    if not members:
        return ["" for _ in vs]
    kinds = {v.kind for v in members}
    if len(kinds) > 1:
        raise TypeError(f"a group holds one kind, not {sorted(kinds)}")
    kind = members[0].kind
    if kind == "ratio":  # a share while every member is within 0–1, else a multiple (#173)
        shared = fmt.is_share("ratio", *(v.amount for v in members))
        kind = "percent" if shared else "multiple"
    with fmt.money_style(members[0].currency):
        div, word = Decimal(1), ""
        if kind == "money":
            top = max(abs(v.amount) for v in members)
            div, word = _scale_of(scale) if scale else _money_scale(top)
        amounts = [_shown_amount(kind, v) / div if v is not None else None for v in vs]
        nums = [a for a in amounts if a is not None]
        top_shown = max(abs(a) for a in nums)
        if exact:
            d = decimals or 0
            while d < _MOST and any(fmt._round(a, d) != a.normalize() for a in nums):
                d += 1
        elif kind == "count":
            d = decimals or 0
        else:
            d = decimals if decimals is not None else _base(kind, top_shown * div, div)
            # no decimal place that is zero in every member ('₹5.8–7.1 L', never '₹5.80–7.10 L')
            while d > (decimals or 0) and all(
                fmt._round(a, d) == fmt._round(a, d - 1) for a in nums
            ):
                d -= 1
            # two members that differ never read alike ('8.1%' and '8.4%', not '8%' twice)
            while d < (decimals or 0) + 2 and _alike(nums, d):
                d += 1
        one = kind in ("money", "rate") and len(set(nums)) == 1
        out = [
            "" if a is None else _member(kind, a, d, sign, word, members[0].per, said)
            for a in amounts
        ]
        # a group of one figure reads as the one money rule writes it: no trailing zeros
        return [_no_trailing_zeros(s) for s in out] if one else out


def _alike(nums: list[Decimal], d: int) -> bool:
    seen: dict[Decimal, Decimal] = {}
    for a in nums:
        r = fmt._round(a, d)
        if r in seen and seen[r] != a:
            return True
        seen[r] = a
    return False


def _member(
    kind: str, a: Decimal, d: int, sign: bool, word: str, per: str | None, said: bool = False
) -> str:
    r = fmt._round(abs(a), d)
    body = fmt.num(abs(a), decimals=d)
    body = _ZEROS.sub("", body) if "." in body else body
    neg, pos = a < 0, a > 0
    if r == 0 and a != 0:  # a member that isn't zero never reads as zero ('<₹0.01 Cr')
        step = f"{Decimal(1).scaleb(-d):f}"
        body, word_ = "<" + step, word
        lead = fmt.MINUS if neg else ""
        return lead + _wrap(kind, body, word_, per, said)
    if r == 0:
        return _wrap(kind, "0", "", per, said)
    lead = fmt.MINUS if neg else "+" if sign and pos else ""
    return lead + _wrap(kind, body, word, per, said)


_SAID = {"days": " days", "hours": " hours", "m": " metres"}


def _wrap(kind: str, body: str, word: str, per: str | None, said: bool = False) -> str:
    if kind in ("money", "rate"):
        tail = f" a {per}" if said and kind == "rate" and per else ""
        if body.startswith("<"):
            return "<" + fmt.currency_symbol() + body[1:] + word + tail
        return fmt.currency_symbol() + body + word + tail
    if said and kind in ("days", "hours"):
        return body + _SAID[kind]
    if said and kind == "quantity" and per in _SAID:
        return body + _SAID[per]
    if kind == "percent":
        return body + "%"
    if kind == "points":
        return f"{body} point{'' if body == '1' else 's'}"
    if kind == "multiple":
        return body + "×"
    if kind == "days":
        return body + " d"
    if kind == "hours":
        return body + " h"
    if kind == "quantity":
        return f"{body} {per}"
    if kind == "duration":
        return body + (" ms" if per == "ms" else " s")
    return body


_HEAD = re.compile(r"^([+−]?)([₹$<]*)(.*?)(\s?(?:Cr|L|[KMB]|%|×|d|h|m|points?))?$")


def join_range(a: str, b: str) -> str:
    """Two ends of a range written by `N.group`, the unit once: '₹0.86–1.12 Cr', '94–99%',
    '37–50 d'; ends that read alike are said once; ends of different signs in full
    ('−₹20 L to ₹40 L')."""
    if a == b:
        return a
    ma, mb = _HEAD.match(a), _HEAD.match(b)
    if ma is None or mb is None:
        return f"{a}–{b}"
    sa, pa, ba, ua = ma.group(1), ma.group(2), ma.group(3), ma.group(4) or ""
    sb, pb, bb, ub = mb.group(1), mb.group(2), mb.group(3), mb.group(4) or ""
    if sa != sb or sb == fmt.MINUS or "<" in pa + pb or ua != ub or pa != pb:
        return f"{a} to {b}"
    return f"{sa}{pa}{ba}–{bb}{ub}"


def _show_filter(v: Value, **kw: Any) -> str:
    """`{{ N.money(x) | show }}`: a template prints only typed values (a bare number fails)."""
    return N.show(v, **kw)


def install(env: Any) -> None:
    """A Jinja environment prints figures through typed values: `N` to make one, `show` to
    print it (`{{ N.percent(share) | show(decimals=1) }}`)."""
    env.globals["N"] = N
    env.filters["show"] = _show_filter
