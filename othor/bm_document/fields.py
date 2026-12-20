# SPDX-License-Identifier: Apache-2.0
"""The field readers (U2, step 3): one entry's "Label: value" written by the owner → the record
body it means, by code. A value code can't read raises `CantRead`; it becomes a row Othor AI
reads with the model, or one "for the chat". Numbers come only from the owner's own words.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from othor.bm_document.build import UNIT_NAME
from othor.bm_document.split import norm


class CantRead(ValueError):
    pass


YES = {
    "yes",
    "y",
    "accept",
    "accepted",
    "ok",
    "okay",
    "agreed",
    "agree",
    "sure",
    "go ahead",
    "do it",
    "yes please",
    "correct",
    "right",
    "true",
}
NO = {
    "no",
    "n",
    "decline",
    "declined",
    "not now",
    "reject",
    "rejected",
    "skip",
    "no thanks",
    "don't",
    "do not",
    "false",
    "wrong",
}
GRAINS = {
    "day": "day",
    "daily": "day",
    "week": "week",
    "weekly": "week",
    "month": "month",
    "monthly": "month",
}
UNITS = {v.casefold(): k for k, v in UNIT_NAME.items()} | {
    "inr": "inr",
    "rupees": "inr",
    "₹": "inr",
    "count": "count",
    "a count": "count",
    "number": "count",
    "metres": "metres",
    "meters": "metres",
    "days": "days",
    "hours": "hours",  # #146
    "hrs": "hours",
    "%": "percent",
    "percent": "percent",
    "share": "ratio",
    "a share": "ratio",
    "₹ per metre": "inr_per_metre",
}


@dataclass
class Ctx:
    """What the readers match names against: the live records, by key and by name."""

    records: dict[tuple[str, str], dict[str, Any]]
    refs: dict[str, tuple[str, str]]  # "N4" → ("metric", "rebates")
    today: dt.date
    metric_names: dict[str, str] = field(default_factory=dict)
    breakdown_names: dict[str, str] = field(default_factory=dict)
    owner_names: dict[str, str] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)  # casefold term → casefold means

    @classmethod
    def of(
        cls,
        records: dict[tuple[str, str], dict[str, Any]],
        refs: dict[str, tuple[str, str]],
        today: dt.date,
    ) -> Ctx:
        c = cls(records, refs, today)
        for (t, k), b in records.items():
            if t == "metric":
                c.metric_names[k] = str(b.get("name") or k)
            elif t == "breakdown":
                c.breakdown_names[k] = str(b.get("name") or k)
            elif t == "owner":
                c.owner_names[k] = str(b.get("name") or k)
            elif t == "alias":
                c.aliases[str(b.get("term", "")).casefold()] = str(b.get("means", "")).casefold()
        return c

    def find(self, kind: str, text: str) -> str | None:
        """A record's key from its id ("N4"), its name, its key, or an alias of its name."""
        t = norm(text).strip(" .")
        m = re.search(r"\(([A-Z]\d+)\)\s*$", t) or re.fullmatch(r"([A-Z]\d+)", t)
        if m and m.group(1) in self.refs and self.refs[m.group(1)][0] == kind:
            return self.refs[m.group(1)][1]
        t = re.sub(r"\s*\([A-Z]\d+\)\s*$", "", t).casefold()
        names = {
            "metric": self.metric_names,
            "breakdown": self.breakdown_names,
            "owner": self.owner_names,
        }[kind]
        for k, n in names.items():
            if n.casefold() == t or k.casefold() == t:
                return k
        means = self.aliases.get(t)
        if means:
            for k, n in names.items():
                if n.casefold() == means:
                    return k
        return None


def parse_date(text: str) -> dt.date:
    t = norm(text).strip(" .").removeprefix("by ").strip()
    for f in (
        "%d %b %Y",
        "%d %B %Y",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%b %d %Y",
        "%B %d %Y",
        "%d %b, %Y",
        "%B %d, %Y",
        "%b %d, %Y",
    ):
        try:
            return dt.datetime.strptime(t, f).date()
        except ValueError:
            continue
    raise CantRead("date")


AMOUNT = re.compile(
    r"[₹$]?\s*-?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?\s*"
    r"(?:cr|crore|crores|l|lakh|lakhs|lac|lacs|k|m|mn|million|b|bn|billion|%|d|days|metres|m)?\b",
    re.I,
)

MULTIPLE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:×|x\b)")  # a ratio above 1: "2.2×" (#173)
MINUS_BEFORE = re.compile(r"(?:^|\s)[−-]$")  # "−₹5 L", "−5%": the sign sits against the amount


def amount(text: str, unit: str | None) -> Decimal:
    """The first amount in the owner's words, in the number's unit ('₹65 Cr', '45 days', '40%')."""
    from othor.briefs import values

    times = MULTIPLE.search(text) if unit == "ratio" else None
    if times:
        return Decimal(times.group(1).replace(",", ""))
    m = AMOUNT.search(text)
    if not m:
        raise CantRead("amount")
    raw = m.group(0).strip()
    if MINUS_BEFORE.search(text[: m.start()]) and not m.group(0)[0].isspace():
        raw = f"-{raw}"
    if unit in ("percent", "ratio") and not raw.endswith("%"):
        raw += "%"
    try:
        return values.parse(unit, raw.replace("days", "d").replace(" d", "d"))
    except (ValueError, InvalidOperation):
        try:
            return values.parse(unit, re.sub(r"[a-z%]+$", "", raw, flags=re.I).strip())
        except (ValueError, InvalidOperation) as e:
            raise CantRead("amount") from e


def plain(d: Decimal) -> str:
    d = d.normalize()
    return format(d.quantize(Decimal(1)) if d == d.to_integral_value() else d, "f")


def parse_target(text: str, unit: str | None, body: dict[str, Any]) -> dict[str, Any]:
    t = norm(text).casefold()
    direction = body.get("direction", "at_least")
    less, more = r"(below|under|less than)", r"(above|over|more than)"
    if re.search(rf"\b(at least|min|(no|not) {less})\b", t):
        direction = "at_least"
    elif re.search(rf"\b(at most|max|(no|not) {more}|{less})\b", t):
        direction = "at_most"
    elif re.search(rf"\b{more}\b", t):
        direction = "at_least"
    out = {**body, "target": plain(amount(text, unit)), "direction": direction}
    if "financial year" in t or "for the year" in t:
        out["aggregate"] = "fiscal_year_total"
    return out


def parse_unit(text: str, body: dict[str, Any]) -> dict[str, Any]:
    t = norm(text).casefold()
    unit_part, _, grain_part = t.rpartition(", by ")
    if not grain_part or grain_part.strip() not in GRAINS:
        m = re.search(r"\b(daily|weekly|monthly|day|week|month)\b", t)
        if not m:
            raise CantRead("grain")
        grain = GRAINS[m.group(1)]
        unit_part = t[: m.start()].strip(" ,").removesuffix(" by").strip(" ,")
    else:
        grain = GRAINS[grain_part.strip()]
    unit = UNITS.get(unit_part.strip()) if unit_part.strip() else body.get("unit")
    if unit is None:
        raise CantRead("unit")
    return {**body, "unit": unit, "grain": grain}


def parse_good(text: str, body: dict[str, Any], today: dt.date) -> dict[str, Any]:
    from othor.ontology import good_direction as gd

    t = norm(text).casefold().strip(" .")
    way = None
    low = high = None
    if t in ("up", "goes up", "higher", "when it goes up", "up is good", "more"):
        way = "up"
    elif t in ("down", "goes down", "lower", "when it goes down", "down is good", "less"):
        way = "down"
    elif "watch" in t:
        way = "watch"
    elif t in ("not set", "—", "-", ""):
        return {k: v for k, v in body.items() if not k.startswith("good_")}
    else:
        m = re.search(r"(?:between\s+)?(.+?)\s*(?:and|to|–|-)\s*(.+)$", t)
        if not m:
            raise CantRead("good")
        unit = body.get("unit")
        if unit == "ratio" and "×" in t:  # a multiple, "2.2× and 3.6×" (#174): as written
            nums = [re.search(r"\d[\d,]*(?:\.\d+)?", x) for x in (m.group(1), m.group(2))]
            if not all(nums):
                raise CantRead("range")
            lo, hi = (Decimal(n.group(0).replace(",", "")) for n in nums if n)
        else:
            lo, hi = amount(m.group(1), unit), amount(m.group(2), unit)
        way, low, high = "range", lo, hi
        if low >= high:
            raise CantRead("range")
    try:
        return gd.body_with(body, way, low=low, high=high, by="you", at=today)
    except ValueError as e:
        raise CantRead("good") from e


def parse_list(text: str) -> list[str]:
    t = norm(text)
    if t in ("—", "-", "") or t.casefold() in ("none", "no one yet", "every number"):
        return []
    return [x.strip() for x in re.split(r",|;|\band\b", t) if x.strip()]


def parse_breakdowns(text: str, ctx: Ctx) -> list[str]:
    out = []
    for name in parse_list(text):
        k = ctx.find("breakdown", name)
        if k is None:
            raise CantRead("breakdown")
        out.append(k)
    return out


def parse_metrics(text: str, ctx: Ctx) -> list[str]:
    out = []
    for name in parse_list(text):
        k = ctx.find("metric", name)
        if k is None:
            raise CantRead("metric")
        out.append(k)
    return out


def parse_owns(text: str, ctx: Ctx) -> list[str]:
    """An owner's areas as the document writes them (fixes 0.42.1): an entry by its number ("A
    cross-check (R5)"), a number or a breakdown by its name, a Sweep check or a key in words by
    the key it was written from, else the plain words ("Coimbatore")."""
    from othor.engine.sweep_text import LABELS
    from othor.ontology.areas import in_words

    known = {v.casefold(): k for k, v in LABELS.items()}
    for (t, _k), b in ctx.records.items():
        if t == "owner":
            for a in b.get("areas") or []:
                known.setdefault(in_words(str(a)).casefold(), str(a))
    out = []
    for x in parse_list(text):
        m = re.search(r"\(([A-Z]\d+)\)\s*$", norm(x))
        if m and m.group(1) in ctx.refs and ctx.refs[m.group(1)][0] != "owner":
            out.append(ctx.refs[m.group(1)][1])
            continue
        out.append(
            ctx.find("metric", x)
            or ctx.find("breakdown", x)
            or known.get(norm(x).strip(" .").casefold())
            or x
        )
    return out


OPS = {"+": "+", "-": "-", "−": "-", "–": "-", "×": "*", "*": "*", "x": "*", "÷": "/", "/": "/"}


def parse_formula(text: str, ctx: Ctx, orig: Any) -> dict[str, Any]:
    """'Invoiced value (N2) − Credit notes (N3) − Rebates (N4)' → the formula, numbers by their
    ids or names and + − × ÷ only; anything else is the model's or the chat's."""
    from othor.ontology.types import walk

    missing = {str(n["metric"]): n.get("missing", "zero") for n in walk(orig) if "metric" in n}
    t = norm(text)
    keys: list[str] = []

    def take(k: str) -> str:
        keys.append(k)
        return f" @{len(keys) - 1} "

    def by_ref(m: re.Match[str]) -> str:
        ref = m.group(2)
        if ref not in ctx.refs or ctx.refs[ref][0] != "metric":
            raise CantRead("formula ref")
        return take(ctx.refs[ref][1])

    t = re.sub(r"([^()+\-−–×÷*/@]*?)\s*\(([A-Z]\d+)\)", by_ref, t)
    names = sorted(ctx.metric_names.items(), key=lambda kv: -len(kv[1]))
    for k, n in names:

        def named(_m: re.Match[str], k: str = k) -> str:
            return take(k)

        t = re.sub(rf"(?<![@\w]){re.escape(n)}(?!\w)", named, t, flags=re.I)
    tokens = re.findall(r"@\d+|[()+\-−–×÷*/]|\S+", t)
    pos = 0

    def peek() -> str | None:
        return tokens[pos] if pos < len(tokens) else None

    def atom() -> dict[str, Any]:
        nonlocal pos
        tok = peek()
        if tok == "(":
            pos += 1
            e = expr()
            if peek() != ")":
                raise CantRead("formula")
            pos += 1
            return e
        if tok and tok.startswith("@"):
            pos += 1
            k = keys[int(tok[1:])]
            return {"metric": k, "missing": missing.get(k, "zero")}
        raise CantRead("formula")

    def term() -> dict[str, Any]:
        nonlocal pos
        left = atom()
        while peek() in ("×", "*", "÷", "/"):
            op = OPS[str(peek())]
            pos += 1
            left = {"op": op, "args": [left, atom()]}
        return left

    def expr() -> dict[str, Any]:
        nonlocal pos
        left = term()
        while peek() in ("+", "-", "−", "–"):
            op = OPS[str(peek())]
            pos += 1
            left = {"op": op, "args": [left, term()]}
        return left

    out = expr()
    if pos != len(tokens):
        raise CantRead("formula")
    return out


def strip_missing(n: Any) -> Any:
    if isinstance(n, dict):
        return {k: strip_missing(v) for k, v in n.items() if k != "missing"}
    if isinstance(n, list):
        return [strip_missing(x) for x in n]
    return n


MONTHS = {m.casefold(): i for i, m in enumerate(calendar.month_abbr) if m} | {
    m.casefold(): i for i, m in enumerate(calendar.month_name) if m
}


def _day_month(t: str) -> str:
    m = re.fullmatch(r"(\d{1,2})\s+([a-z]+)", t.strip()) or re.fullmatch(
        r"([a-z]+)\s+(\d{1,2})", t.strip()
    )
    if not m:
        raise CantRead("day")
    a, b = m.group(1), m.group(2)
    day, mon = (a, b) if a.isdigit() else (b, a)
    if mon not in MONTHS:
        raise CantRead("month")
    return f"{MONTHS[mon]:02d}-{int(day):02d}"


def parse_window(text: str, orig: dict[str, Any]) -> dict[str, Any]:
    t = norm(text).casefold().strip(" .")
    m = re.fullmatch(r"(?:from\s+)?(.+?)\s+(?:to|until|till|–|-)\s+(.+?)(,?\s*every year)?", t)
    if not m:
        raise CantRead("window")
    a, b, yearly = m.group(1), m.group(2), m.group(3)
    if yearly or (orig.get("kind") == "annual" and not re.search(r"\d{4}", t)):
        return {"kind": "annual", "start": _day_month(a), "end": _day_month(b)}
    start, end = parse_date(a), parse_date(b)
    if end < start:
        raise CantRead("window")
    return {"kind": "range", "start": start.isoformat(), "end": end.isoformat()}


def parse_code_map(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in parse_list(text):
        m = re.fullmatch(r"(\S+?)\s*(?:=|→|:)?\s+(.+)", part)
        if not m:
            raise CantRead("code map")
        out[m.group(1)] = m.group(2).strip()
    if not out:
        raise CantRead("code map")
    return out


def parse_watch(text: str, unit: str | None) -> tuple[str, str]:
    t = norm(text).casefold()
    if re.search(r"\b(below|under|falls|drops|less)\b", t):
        direction = "below"
    elif re.search(r"\b(above|over|goes|rises|more|exceeds)\b", t):
        direction = "above"
    else:
        raise CantRead("watch")
    return direction, plain(amount(text, unit))


def answer_kind(text: str) -> str | None:
    t = norm(text).casefold().strip(" .!")
    if t in YES or (t.startswith(("yes,", "yes ")) and len(t) < 12):
        return "yes"
    if t in NO or (t.startswith(("no,", "no ")) and len(t) < 12):
        return "no"
    return None


def slug(text: str, n: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.casefold()).strip("_")
    s = s if s and s[0].isalpha() else "x_" + s
    return s[:n] or "entry"
