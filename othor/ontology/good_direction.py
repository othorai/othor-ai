# SPDX-License-Identifier: Apache-2.0
"""Good direction (Business Model 2.8, 0.40): the way the owner wants each number to move.

A metric record carries `good_when`: `up`, `down`, `range` (with `good_low` and `good_high` in
the number's own stored unit: a percent as a fraction) or `watch`, and who set it (`good_by`:
`name` from its name by code, `othor_ai` an Othor AI suggestion the owner applied, `you`) and
when (`good_at`). It is filled in this order:

1. a goal wins: "at least" is up, "at most" is down (read where goals are, never stored here);
2. code, from the number's name and unit, with no model (`from_name`): a new number gets it as
   it is added;
3. Othor AI suggests the rest (`othor.home.directions_ai`), as drafts in To review;
4. without a model, an unclear number has no setting and the night treats it as before.

Pure: no session, no model; the night may use it (non-negotiable 4).
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any

from othor.core.numbers import N

WAYS = ("up", "down", "range", "watch")
BY = ("name", "othor_ai", "you")

# the select's choices (the metric panel and To review), in the mock's order
CHOICES = (
    ("up", "↑ Good when up"),
    ("down", "↓ Good when down"),
    ("range", "↔ Best within a range"),
    ("watch", "• Just watch it"),
)
SHORT = {"up": "↑ Up", "down": "↓ Down", "range": "↔ Range", "watch": "• Just watch"}
PHRASE = {
    "up": "good when it goes up",
    "down": "good when it goes down",
    "range": "best within a range",
    "watch": "just watch it",
}

# word stems in a number's key or name. Order matters: a stock-out is plainly bad; a stock,
# inventory or cover is never plainly one way (too little and too much both hurt: days of cover
# are not days to pay, #169); then a word that says lower is better wins over one that says
# higher ("days to collect", "lead time", "cost of sales"); a share or mix is neither
_DOWN_FIRST = ("stockout",)
_NEITHER_FIRST = ("stock", "inventor", "cover")
_DOWN = (
    "day",
    "time",
    "cost",
    "expens",
    "overdue",
    "defect",
    "reject",
    "return",
    "complain",
    "lapse",
    "cancel",
    "pending",
    "refund",
    "discount",
    "write",
    "loss",
    "churn",
    "dso",
    "freight",
)
# whole words that say something bad happened (#169: "Customers paying late" read up from
# "customer"); whole words, so 'latest', 'mission' and 'delayering' don't count. They are read
# with `_DOWN`, before any good subject word
_DOWN_WORDS = frozenset(
    ("late", "lateness", "unpaid", "delay", "delays", "delayed", "missed", "missing")
)
_NEITHER = ("share", "mix")
_UP = (
    "revenue",
    "sale",
    "order",
    "cash",
    "customer",
    "lead",
    "margin",
    "premium",
    "collection",
    "ontime",
)


def _words(key: str, m: dict[str, Any]) -> list[str]:
    # `_` and `-` are word breaks here (`\b` sees none inside `on_time_rate`, #169)
    text = re.sub(r"[_\-]+", " ", f"{key} {m.get('name') or ''}".lower())
    text = re.sub(r"\bon\s+time\b", "ontime", text)  # on-time is not a time
    text = re.sub(r"\bout\s+of\s+stock\b|\bstock\s+outs?\b", "stockout", text)
    return [w for w in re.split(r"[^a-z]+", text) if w]


def _has(words: list[str], stems: tuple[str, ...]) -> bool:
    return any(w.startswith(s) for w in words for s in stems)


def from_name(key: str, m: dict[str, Any]) -> str | None:
    """`up` or `down` when the name (or the unit: a number of days) plainly says which way is
    good; None when code can't tell (Othor AI suggests those)."""
    words = _words(key, m)
    if _has(words, _DOWN_FIRST):
        return "down"
    if _has(words, _NEITHER_FIRST):
        return None
    if _has(words, _DOWN) or _DOWN_WORDS & set(words) or m.get("unit") == "days":
        return "down"
    if _has(words, _NEITHER):
        return None
    if _has(words, _UP):
        return "up"
    return None


def lower_good_words() -> tuple[str, ...]:
    """The stems that say lower is better (goal suggestions read them too)."""
    return _DOWN


def summable(m: dict[str, Any]) -> bool:
    """A flow counted in ₹, units or metres: its value depends on the period's length, so a
    range in its own unit means nothing across grains (a range is for levels, rates, days)."""
    return m.get("kind", "flow") == "flow" and m.get("unit") in ("inr", "count", "metres", None)


def can_range(m: dict[str, Any]) -> bool:
    return not summable(m)


def choices(m: dict[str, Any]) -> list[tuple[str, str]]:
    return [c for c in CHOICES if c[0] != "range" or can_range(m)]


def of_metric(m: dict[str, Any]) -> dict[str, Any] | None:
    """The metric's own setting, as the engine reads it: {way, low, high} (low and high as
    Decimals for a range); None when it has none, or a range it can't use."""
    way = m.get("good_when")
    if way in ("up", "down", "watch"):
        return {"way": way}
    if way == "range" and can_range(m):
        lo, hi = m.get("good_low"), m.get("good_high")
        if lo is not None and hi is not None:
            return {"way": "range", "low": Decimal(str(lo)), "high": Decimal(str(hi))}
    return None


_GRAINS = ("day", "week", "month")


def copy_of(key: str, m: dict[str, Any], base: str) -> bool:
    """`key` is the same number as `base` kept at another grain or in its family: in `base`'s
    family, a bare formula over it, or named `<base>_<grain>` (`rework_hours_month`)."""
    if key == base:
        return False
    f = m.get("formula")
    return (
        m.get("family") == base
        or (isinstance(f, dict) and f.get("metric") == base and set(f) <= {"metric", "missing"})
        or key in {f"{base}_{g}" for g in _GRAINS}
    )


def goal_way(
    goals: list[dict[str, Any]], metric: str, metrics: dict[str, Any] | None = None
) -> str | None:
    """A goal wins (at least: up; at most: down), when every goal on the number agrees.
    `metrics` given (the directions pass, #169): a goal on the number's own copy at another grain
    (`copy_of`) counts too, so a goal kept on `rework_hours_month` sets `rework_hours`. The
    night reads only the number's own goals (`effective`)."""

    def on(g: dict[str, Any]) -> bool:
        k = str(g.get("metric") or "")
        if k == metric:
            return True
        return metrics is not None and copy_of(k, metrics.get(k) or {}, metric)

    ways = {
        "up" if g.get("direction", "at_least") == "at_least" else "down" for g in goals if on(g)
    }
    return ways.pop() if len(ways) == 1 else None


def effective(
    spec_metrics: dict[str, Any], goals: list[dict[str, Any]], metric: str
) -> dict[str, Any] | None:
    """What the night reads for `metric`: a goal's way first ({way, from: goal}), else the
    metric's own setting ({way, low?, high?, from: setting}); None when neither."""
    g = goal_way(goals, metric)
    if g is not None:
        return {"way": g, "from": "goal"}
    own = of_metric(spec_metrics.get(metric) or {})
    return {**own, "from": "setting"} if own else None


def round_bounds(low: float, high: float) -> tuple[Decimal, Decimal]:
    """A range read for people: two significant figures, the low end rounded down and the high
    end up, so the range never shrinks (18.3–26.4 days → 18–27)."""

    def step(v: float) -> Decimal:
        a = abs(Decimal(str(v)))
        if a == 0:
            return Decimal(1)
        return Decimal(1).scaleb(a.adjusted() - 1)

    lo, hi = Decimal(str(low)), Decimal(str(high))
    q = min(step(low), step(high))
    out_lo = (lo / q).to_integral_value(rounding=ROUND_FLOOR) * q
    out_hi = (hi / q).to_integral_value(rounding=ROUND_CEILING) * q
    return _flat(out_lo), _flat(out_hi)


def _flat(d: Decimal) -> Decimal:
    return Decimal(f"{d.normalize():f}")


def usual_range(values: list[Any]) -> tuple[Decimal, Decimal] | None:
    """The suggested range for a number: its p10–p90 over the values given (its last 12 months),
    rounded (`round_bounds`); None with fewer than 4 values or no spread."""
    from othor.engine.detectors.common import percentile

    xs = [float(v) for v in values if v is not None]
    if len(xs) < 4:
        return None
    lo, hi = percentile(xs, 0.10), percentile(xs, 0.90)
    if hi <= lo:
        return None
    return round_bounds(lo, hi)


def last_year(points: list[Any], metric: str, grain: str, today: dt.date) -> list[Decimal]:
    """The metric's total values over the 12 months to `today` at its own grain."""
    since = today - dt.timedelta(days=365)
    return [
        p.value
        for p in points
        if p.metric == metric
        and p.grain == grain
        and p.breakdown == ""
        and p.complete
        and p.value is not None
        and since < p.period <= today
    ]


def body_with(
    body: dict[str, Any],
    way: str,
    *,
    low: Decimal | str | None = None,
    high: Decimal | str | None = None,
    by: str,
    at: dt.date | None,
) -> dict[str, Any]:
    """A metric body with its good direction set (the range's ends only for a range)."""
    if way not in WAYS or by not in BY:
        raise ValueError("unknown good direction")
    out = {k: v for k, v in body.items() if not k.startswith("good_")}
    out["good_when"] = way
    if way == "range":
        if low is None or high is None or Decimal(str(low)) >= Decimal(str(high)):
            raise ValueError("a range needs a low end below its high end")
        out["good_low"], out["good_high"] = f"{Decimal(str(low)):f}", f"{Decimal(str(high)):f}"
    out["good_by"] = by
    if at is not None:
        out["good_at"] = at.isoformat()
    return out


def filled(key: str, body: dict[str, Any], prev: dict[str, Any] | None) -> dict[str, Any]:
    """A metric body as it is written (`service.apply`): one that says nothing about its good
    direction keeps the one it had; a new number gets one from its name when code can tell."""
    if "good_when" in body or body.get("status") in ("declined",):
        return body
    if prev is not None:
        kept = {k: v for k, v in prev.items() if k.startswith("good_")}
        return {**body, **kept} if kept else body
    way = from_name(key, body)
    return {**body, "good_when": way, "good_by": "name"} if way else body


def multiple(m: dict[str, Any], *vals: Any) -> bool:
    """A ratio whose range (or usual level) leaves 0–1 is a multiple, 2.2–3.6× (#174): shown and
    typed as itself, never ×100. The one rule of `fmt.is_share` (#173)."""
    from othor.core import fmt

    vs = [Decimal(str(v)) for v in vals if v not in (None, "")]
    return m.get("unit") == "ratio" and bool(vs) and not fmt.is_share("ratio", *vs)


def in_unit(m: dict[str, Any], v: Decimal | str, *, times: bool = False) -> Decimal:
    """A stored range end as the owner types it: a percent or a share as a percent; a multiple
    (`times`) as itself."""
    d = Decimal(str(v))
    return d * 100 if m.get("unit") in ("percent", "ratio") and not times else d


def from_unit(m: dict[str, Any], v: Decimal | str, *, times: bool = False) -> Decimal:
    d = Decimal(str(v))
    return d / 100 if m.get("unit") in ("percent", "ratio") and not times else d


UNIT_WORD = {
    "days": "days",
    "hours": "hours",
    "percent": "%",
    "ratio": "%",
    "inr": "₹",
    "inr_per_metre": "₹ per metre",
    "metres": "metres",
    "count": "",
}


def unit_word(unit: str | None) -> str:
    """A number's unit in words beside a typed limit, money in the company's currency ("$" and
    "$ per metre" for a USD company, #224; `UNIT_WORD` keeps the rupee forms as written)."""
    from othor.core import fmt

    word = UNIT_WORD.get(str(unit or "inr"), "")
    return word.replace("₹", fmt.currency_symbol())


def range_text(m: dict[str, Any], low: Any, high: Any) -> str:
    """'18–26 days', '3–5%', '₹30 L–₹45 L': the range in the number's own words."""
    from othor.briefs import values

    unit = m.get("unit")
    if unit in ("days", "hours"):
        return f"{_plain(Decimal(str(low)))}–{_plain(Decimal(str(high)))} {unit}"
    if multiple(m, low, high):  # #174: '2.2–3.6×', never '220–360%'
        return f"{_plain(Decimal(str(low)))}–{_plain(Decimal(str(high)))}×"
    if unit in ("percent", "ratio"):
        return f"{_plain(in_unit(m, low))}–{_plain(in_unit(m, high))}%"
    return f"{values.text(unit, low)}–{values.text(unit, high)}"


def _plain(d: Decimal) -> str:

    s = N.show(N.number(d), decimals=1)
    return s[:-2] if s.endswith(".0") else s
