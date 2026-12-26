# SPDX-License-Identifier: Apache-2.0
"""Sweep's words for a finding (M6b, docs/04 §7 and §9): title, line, consequence, why you
haven't seen this, the question to ask, possible reasons with what would settle each, the rows
it shows. Rule-based templates filled from the finding's computed slots only: no model, and no
number that isn't in the finding (non-negotiable 1; `tests/unit/engine/test_sweep_text.py`).

Pure: the same finding and spec give the same text. `TEXT_VERSION` is stored with it.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from typing import Any

from othor.core import figtrace, fmt
from othor.core.numbers import N

TEXT_VERSION = "1"
# 2 (fixes 0.42.1, a partner's brief of 27 Nov 2026): a step on one part of a number names the part
# ("Premium collected in the Himalayan zone stepped up"), so two parts' steps never read alike; a
# group gone quiet names no source key ("Your data has no status…", the source's own name where
# the page knows it), says its usual gap in the entity's words ("every day", never "1 → 1 d") and
# no "a year outside view". Figure style 4 (`values.figure_style`); a run sealed before writes 1.
NAMED_VERSION = "2"
_NAMED: ContextVar[bool] = ContextVar("othor_named_parts", default=True)
_SOURCE_NAMES: ContextVar[dict[str, str] | None] = ContextVar("othor_source_names", default=None)


@contextmanager
def named_parts(on: bool) -> Iterator[None]:
    """Whether finding words take text version 2 (fixes 0.42.1); off replays a run sealed before."""
    token = _NAMED.set(bool(on))
    try:
        yield
    finally:
        _NAMED.reset(token)


def named() -> bool:
    return _NAMED.get()


# 3 (0.42.2, 28 Nov 2026): one account or partner gone quiet speaks in the entity's own words in
# its reasons, chart and rhythm (#182); the tax-id reason only where the entity has a tax-id
# column; a table's or entity's thing in plain singular ("policy", never "policie", #185); a name
# ending in s owns with an apostrophe alone ("Exports’", #187). Figure style 5; before, version 2.
WORDS_VERSION = "3"
_V3: ContextVar[bool] = ContextVar("othor_entity_words", default=True)


@contextmanager
def entity_words(on: bool) -> Iterator[None]:
    """Whether finding words take text version 3 (0.42.2); off replays a run sealed before."""
    token = _V3.set(bool(on))
    try:
        yield
    finally:
        _V3.reset(token)


def v3() -> bool:
    return _V3.get()


# 4 (0.42.3, the 100-night test of 29 Nov 2026): an account in a bank breakdown is "the HDFC
# current account", never "the HDFC current bank"; two systems that differ are named in plain
# words ("your MySQL database and the MIS-Weekly sheet"), never "erp_db (MySQL) · derived".
# Figure style 6; before, version 3.
PLAIN_VERSION = "4"
_V4: ContextVar[bool] = ContextVar("othor_plain_sides", default=True)
_ACCOUNT_KINDS = {"current", "savings", "od", "cc", "overdraft", "escrow"}


@contextmanager
def plain_sides(on: bool) -> Iterator[None]:
    """Whether finding words take text version 4 (0.42.3); off replays a run sealed before."""
    token = _V4.set(bool(on))
    try:
        yield
    finally:
        _V4.reset(token)


def v4() -> bool:
    return _V4.get()


# 5 (0.45, #253, indigodemo 3 Dec 2026): two figures of one source that differ name what each is
# ("Collections and bank credits in ERP differ by …"), never the same source label twice
# ("erp_db_demo (MySQL) and erp_db_demo (MySQL) differ by …"). Figure style 8; before, version 4.
SIDES_VERSION = "5"
_V5: ContextVar[bool] = ContextVar("othor_named_sides", default=True)


@contextmanager
def named_sides(on: bool) -> Iterator[None]:
    """Whether finding words take text version 5 (0.45); off replays a run sealed before."""
    token = _V5.set(bool(on))
    try:
        yield
    finally:
        _V5.reset(token)


def v5() -> bool:
    return _V5.get()


# 6 (0.48 F3, "One figure, one place", owner 4 Dec 2026): a finding's words keep, beside each text
# that holds a figure or a meaning word, the same text with it as a token and what each token is
# (`tokens`: `othor.core.figtrace`), so a page writes its figures again through today's one
# formatter. The texts themselves are as version 5 writes them. Figure style 10; before, none.
TOKENS_VERSION = "6"
_V6: ContextVar[bool] = ContextVar("othor_figure_tokens", default=True)


@contextmanager
def figure_tokens(on: bool) -> Iterator[None]:
    """Whether stored words keep their figures as tokens (0.48); off replays a run sealed before."""
    token = _V6.set(bool(on))
    try:
        yield
    finally:
        _V6.reset(token)


def v6() -> bool:
    return _V6.get()


# 7 (0.49.3, #294 #295, the 100-night run of 6 Dec 2026): plain words for two numbers that stop
# moving together ("Freight expense and metres dispatched moved together less: from closely to
# hardly at all", never "Correlation fell from 0.75 to −0.26"; the measure stays in the finding's
# provenance), and two ends that are the same figure said once ("before, all at 100%", never
# "100% to 100%"). Figure style 11; before, version 6.
PLAIN_WORDS_VERSION = "7"
_V7: ContextVar[bool] = ContextVar("othor_plain_words", default=True)


@contextmanager
def plain_words(on: bool) -> Iterator[None]:
    """Whether finding words take text version 7 (0.49.3); off replays a run sealed before."""
    token = _V7.set(bool(on))
    try:
        yield
    finally:
        _V7.reset(token)


def v7() -> bool:
    return _V7.get()


def together(r: Any) -> str:
    """How closely two numbers move together, in plain words, from how closely they track each
    other week by week (−1 to 1): "closely", "fairly closely", "hardly at all", "the opposite
    way"."""
    x = Decimal(str(r))
    if x >= Decimal("0.7"):
        return "closely"
    if x >= Decimal("0.4"):
        return "fairly closely"
    if x > Decimal("-0.4"):
        return "hardly at all"
    return "the opposite way"


def together_less(r_before: Any, r_after: Any) -> str:
    """ "moved together less: from closely to hardly at all" (text version 7); one word apart
    only by degree: "from closely to less closely"."""
    was, now = together(r_before), together(r_after)
    if now == was:
        now = "less closely"
    return f"moved together less: from {was} to {now}"


def _an_account(value: str) -> bool:
    return bool(value.split()) and value.split()[-1].lower() in _ACCOUNT_KINDS


def _side(label: str) -> str:
    """One side of a cross-source check in plain words (text version 4): the source's own name
    where the page knows it, "the MIS-Weekly sheet", or "your MySQL database"."""
    src, _, rest = str(label).partition(" · ")
    if src.strip().lower().startswith("google sheets"):
        return f"the {rest.strip()} sheet" if rest.strip() else "your spreadsheet"
    key = src.split(" (", 1)[0].strip()
    got = (_SOURCE_NAMES.get() or {}).get(key)
    if got:
        return got
    kind = src.split(" (", 1)[1].split(")", 1)[0].strip() if " (" in src else ""
    return f"your {kind} database" if kind else "your data"


def _source_key(label: str) -> str:
    """The source a cross-check side reads, without its kind: "erp_db" for "erp_db (MySQL)" and
    "erp_db (MySQL) · derived"; a sheet by its own name."""
    src, _, rest = str(label).partition(" · ")
    if src.strip().lower().startswith("google sheets"):
        return f"sheet:{rest.strip()}"
    return src.split(" (", 1)[0].strip()


def period_sides(f: dict[str, Any], spec: dict[str, Any]) -> tuple[str, str] | None:
    """The two numbers a periods cross-check compares, by their Business Model names
    ("Collections", "Bank credits"), when both sides read the same source (text version 5);
    None when the sides are two sources, or the check's numbers aren't in the spec."""
    sl = f.get("slots") or {}
    a, b = str(sl.get("a", "")), str(sl.get("b", ""))
    if "count" in sl or not a or _source_key(a) != _source_key(b):
        return None
    return _compared(f, spec)


def _compared(f: dict[str, Any], spec: dict[str, Any]) -> tuple[str, str] | None:
    """A periods cross-check's two numbers by their Business Model names, from its probe."""
    key = str(f.get("family") or "").removeprefix("reconcile:") or str(f.get("metric") or "")
    pr = next(
        (p for p in (spec.get("probes") or {}).get("reconcile") or [] if p.get("key") == key),
        None,
    )
    if pr is None or not pr.get("a") or not pr.get("b"):
        return None
    return _name(spec, str(pr["a"])), _name(spec, str(pr["b"]))


def _owns(name: str) -> str:
    """A name that owns something: "Exports’" in version 3, "Exports’s" before (replay)."""
    return fmt.possessive(name) if v3() else f"{name}’s"


def _one(noun: str) -> str:
    """A thing's singular: plain English in version 3, the old cut before (replay)."""
    return fmt.singular(noun) if v3() else (noun[:-1] if noun.endswith("s") else noun)


@contextmanager
def source_names(names: dict[str, str]) -> Iterator[None]:
    """The sources' own names (Data sources' plain name, `naming.plain`), known to a page, never
    to the run: a run's words say "your data" and the page names the source."""
    token = _SOURCE_NAMES.set(dict(names))
    try:
        yield
    finally:
        _SOURCE_NAMES.reset(token)


LABELS = {
    "net_hiding_gross": "Net hiding gross",
    "changepoint": "Changepoint",
    "rising_variance": "Rising variance",
    "broken_relationship": "Broken relationship",
    "lead_lag": "Lead/lag",
    "concentration": "Concentration",
    "missing_records": "Missing records",
    "process_artefact": "Process artefact",
    "cross_source": "Cross-source contradiction",
    "bimodal_average": "Bimodal average",
    "forecast_breach": "Forecast breach",
}


# 0.47.1 (ABG demo, rule 10): a check's name where the owner reads it (a finding's card in Sweep
# and the brief, the finding's chip, the checks' list) in plain words. A run stores LABELS as it
# always has (replay stays byte for byte); the words are swapped as they are shown.
PLAIN_LABELS = {
    "Changepoint": "Step change",
    "Rising variance": "Widening spread",
    # 0.47.2 (owner, 4 Dec 2026)
    "Net hiding gross": "One part hid another",
    "Bimodal average": "Two groups, one average",
    "Process artefact": "Looks like a data quirk",
    "Lead/lag": "Moves ahead of another",
    # 0.48 (owner, 4 Dec 2026)
    "Broken relationship": "Stopped moving together",
    "Cross-source contradiction": "Two sources disagree",
    "Forecast breach": "Outside its forecast",
    "Missing records": "Records went missing",
    "Concentration": "A few carry most of it",
}


def shown_label(label: Any) -> str:
    """A stored check name as the owner reads it ("Changepoint" -> "Step change")."""
    return PLAIN_LABELS.get(str(label or ""), str(label or ""))


def name_of(detector: str) -> str:
    """A check's name in plain words, from its key."""
    return shown_label(LABELS.get(detector, detector))


def plain_label(f: dict[str, Any]) -> dict[str, Any]:
    """A finding with its stored check name in plain words; the finding itself when unchanged."""
    w = f.get("text")
    if not isinstance(w, dict) or shown_label(w.get("label")) == str(w.get("label") or ""):
        return f
    return {**f, "text": {**w, "label": shown_label(w["label"])}}


# The owner's short names, under each bar of Sweep's detector strip (M15.7b, 13 Nov 2026).
SHORT = {
    "net_hiding_gross": "Net/gross",
    "changepoint": "Shift",
    "concentration": "Skew",
    "forecast_breach": "Breach",
    "rising_variance": "Volatile",
    "broken_relationship": "Decoupled",
    "cross_source": "Conflict",
    "missing_records": "Gaps",
    "lead_lag": "Lag",
    "bimodal_average": "Bimodal",
    "process_artefact": "Artefact",
}

# What each detector finds, in plain words (docs/04 §3), keyed by the registry: the strip's cards
# and the website's list (site_content.CATCHES_C) read the same words.
CATCHES = {
    "net_hiding_gross": "A flat total hiding moves that cancel out underneath",
    "changepoint": "The week a baseline moved, and stayed moved",
    "forecast_breach": (
        "An actual outside the likely range stated before it arrived, or a goal slipping"
    ),
    "rising_variance": "A spread widening before the average moves",
    "broken_relationship": "Two numbers that moved together, until they didn’t",
    "lead_lag": "One number that moves weeks before another",
    "concentration": "A few names carrying most of the value",
    "missing_records": "Customers still marked active who went silent",
    "process_artefact": "Values piling up just under a limit you’ve set",
    "cross_source": "Two systems giving the same number different values",
    "bimodal_average": "An average sitting between two very different groups",
}


@figtrace.recorded("sweep_text.money")
def money(v: Any) -> str:
    """The one money rule (fmt.money, 21 Nov 2026): '₹3.6 Cr', '₹45.3 L', '$1.25M', '$58K'."""
    return N.show(N.money(Decimal(str(v))))


def _tidy(s: str) -> str:
    """'$45.0K' -> '$45K', '$1.20M' -> '$1.2M' (USD keeps no trailing zeros)."""
    import re

    return re.sub(r"(\d)\.?0+([KMB])$", lambda m: m[1] + m[2], s) if "." in s else s


def money_col(values: list[Any]) -> list[str]:
    """A table column of money in one unit (5c, M12b): crore when any value reaches ₹10 L, else
    lakh, so "₹0.11 Cr" never sits above "₹8.0 L"; millions or thousands in a USD company."""
    from othor.briefs import values as vals

    ds = [Decimal(str(v)) for v in values]
    if vals.style_at_least(14):
        return _one_unit_col(ds)
    if any(abs(d) >= fmt.MILLION for d in ds):  # ₹10 L, or $1M (the same figure)
        return [money(d) if abs(d) >= fmt.MILLION else _cr(d) for d in ds]
    return [money(d) for d in ds]


def change_col(values: list[Any]) -> list[str]:
    """A column of changes in one unit, a rise signed '+', a part that didn't move '₹0'."""
    out = money_col(values)
    return [
        "+" + s if Decimal(str(v)) > 0 and s not in ("₹0", "$0") else s
        for v, s in zip(values, out, strict=True)
    ]


def _one_unit_col(ds: list[Decimal]) -> list[str]:
    """Figure style 14 (the finding panel review, owner 7 Dec 2026): one unit per column. Crore
    when any value reaches ₹1 Cr, else lakh when any reaches ₹1 L, else rupees ($M, $K, $ in a
    USD company); a value that rounds to nothing in the column's unit reads ₹0, never "<₹0.1 L"
    (so ₹11.2 L never sits above ₹0.08 Cr)."""
    usd = fmt.is_usd()
    big, mid = (fmt.MILLION, fmt.THOUSAND) if usd else (fmt.CRORE, fmt.LAKH)
    top = max((abs(d) for d in ds), default=Decimal(0))
    zero = "$0" if usd else "₹0"
    if top >= big:
        out = [_cr(d) for d in ds]
    elif top >= mid:
        # a figure the one money rule already says in lakh keeps its trace token (figtrace)
        out = [
            _tidy(N.show(N.money(d), scale="k", decimals=1))
            if usd
            else (money(d) if fmt.LAKH <= abs(d) < fmt.CRORE else N.show(N.money(d), scale="l"))
            for d in ds
        ]
    else:
        return [money(d) for d in ds]
    return [zero if s.lstrip("−-+").startswith("<") else s for s in out]


def _cr(d: Decimal) -> str:
    """In the big unit: crore (₹0.11 Cr), or millions in a USD company ($0.11M)."""
    if fmt.is_usd():
        return _tidy(N.show(N.money(d), scale="m", decimals=2))
    s = N.show(N.money(d), scale="cr", decimals=2)
    head, _, tail = s.partition(" ")
    if "." in head:
        head = head.rstrip("0").rstrip(".")
    return f"{head} {tail}"


def money_tag(f: dict[str, Any]) -> str:
    """The card's money: '₹3.6 Cr', '₹0.8 Cr at risk', '₹1.5 L / month · ₹18 L a year'; for a
    move the number's good direction reads (0.40): 'Up ₹4.36 Cr · good news', 'Good news', 'No
    money attached' (a number to just watch)."""
    slots = f.get("slots", {})
    if f["detector"] == "broken_relationship" and slots.get("money_per_month"):
        month = f"{money(slots['money_per_month'])} / month"
        # 0.42 (owner, 27 Nov 2026): the year the rank uses beside it, so a finding ranked
        # above a bigger-looking one reads why ('₹1.5 L / month · ₹18 L a year')
        if fmt.clearer() and f.get("money"):
            # each amount in its own natural unit ('₹81,437 / month · ₹9.77 L a year'): below a
            # lakh an amount reads in full (owner, 2 Dec 2026: not '₹0.81 L / month')
            return f"{month} · {money(Decimal(str(f['money'])))} a year"
        return month
    if f.get("money") is None:
        if slots.get("good_news"):
            if slots.get("good_step"):
                way = "Up" if f.get("direction") == "up" else "Down"
                return f"{way} {money(slots['good_step'])} · good news"
            return "Good news"
        if slots.get("watch"):
            return "No money attached"
        return ""
    if f["detector"] == "rising_variance" or " at risk " in f" {f.get('money_basis') or ''} ":
        if v3() and f["detector"] == "changepoint" and f.get("direction") == "up":
            # version 3 (#183): a step up on a number with no good direction set isn't money at
            # risk; the business it carries is what's involved ("₹403 Cr involved")
            return f"{money(f['money'])} involved"
        return f"{money(f['money'])} at risk"
    return money(f["money"])


def _d(iso: str | None) -> str:
    return fmt.day_month(dt.date.fromisoformat(str(iso)[:10])) if iso else ""


def _month(iso: str) -> str:
    return dt.date.fromisoformat(str(iso)[:10]).strftime("%B")


def _name(spec: dict[str, Any], metric: str) -> str:
    return str(spec.get("metrics", {}).get(metric, {}).get("name") or metric.replace("_", " "))


def _lower(s: str) -> str:
    return fmt.lower_first(s)


def _unit(f: dict[str, Any], v: Any, decimals: int = 1, *, whole: bool | None = None) -> str:
    """A finding's figure in a sentence, in its number's unit: the one formatter's `said`."""
    from othor.briefs import values as vals

    return vals.said(f.get("slots", {}).get("unit"), v, decimals, whole=whole)


def _amount(f: dict[str, Any], spec: dict[str, Any], v: Any) -> str:
    """A finding's amount in its number's unit, by the one formatter (figure style 9, 0.48: a
    cross-check of two counts said its gap as money); money before, as a run sealed then wrote."""
    from othor.briefs import values as vals

    if not vals.style_at_least(9):
        return money(v)
    unit = f.get("slots", {}).get("unit") or (
        spec.get("metrics", {}).get(f.get("metric")) or {}
    ).get("unit")
    return vals.text(unit or "inr", v)


# figure style 12: a pair of these units is one group of typed values, at the decimals `said`
# writes (money and a rate to three figures of the larger, metres whole)
_PAIRED: dict[str, int | None] = {
    "inr": None,
    "inr_per_metre": None,
    "percent": 1,
    "ratio": 1,
    "days": 1,
    "hours": 1,
    "metres": 0,
}


def _parts_amount(
    f: dict[str, Any], spec: dict[str, Any], group: tuple[Any, ...]
) -> Callable[[Any], str]:
    """The amounts of a move and its parts: from figure style 12 one group of typed values, one
    scale and one decimals ("moved −₹0.19 Cr: South −₹1.40 Cr, West +₹1.21 Cr", #317 d, beside
    the bars of its chart); before, each by the one money rule, as a run sealed then wrote.
    Styles 14–19 wrote each by the one money rule; from 20 one group again (#440)."""
    from othor.briefs import values as vals

    if not vals.style_at_least(12) or (vals.style_at_least(14) and not vals.style_at_least(20)):
        # figure style 14 (the finding panel review, owner 7 Dec 2026): each figure in its own
        # form, the one money rule, so the total reads −₹19 L on every tab and South −₹1.4 Cr
        return lambda v: _amount(f, spec, v)
    unit = f.get("slots", {}).get("unit") or (
        spec.get("metrics", {}).get(f.get("metric")) or {}
    ).get("unit")
    return lambda v: vals.member(
        unit or "inr", Decimal(str(v)), tuple(Decimal(str(x)) for x in group)
    )


def _units(f: dict[str, Any], a: Any, b: Any) -> tuple[str, str]:
    """Two values side by side ("from … to …"): when they differ but round to the same text,
    one more decimal (owner, 27 Nov 2026: never "from 4.1 days to 4.1 days")."""
    from othor.briefs import values as vals

    unit = f.get("slots", {}).get("unit")
    if vals.style_at_least(12) and unit in _PAIRED:  # one group: one scale, one decimals (0.52)
        dec = _PAIRED[unit]
        return (
            vals.member(unit, a, (b,), said=True, decimals=dec),
            vals.member(unit, b, (a,), said=True, decimals=dec),
        )
    # version 3: whole only when both are 100 or more, never "From 100 to 80.0"
    whole = min(abs(Decimal(str(a))), abs(Decimal(str(b)))) >= 100
    ta, tb = _unit(f, a, whole=whole), _unit(f, b, whole=whole)
    if fmt.clearer() and ta == tb and Decimal(str(a)) != Decimal(str(b)):
        ta, tb = _unit(f, a, 2), _unit(f, b, 2)
    return ta, tb


def part(f: dict[str, Any], spec: dict[str, Any]) -> str:
    """The part of a number a finding is on, after the number's name (text version 2): " in the
    Himalayan zone" (the breakdown's own word from the Business Model), " for Tessora EU" (a
    customer or another entity), " in Himalayan" (no word); "" for the whole number."""
    value = str(f.get("breakdown_value") or "")
    if not value:
        return ""
    b = (spec.get("breakdowns") or {}).get(str(f.get("breakdown") or "")) or {}
    if b.get("entity"):
        return f" for {value}"
    if v4() and _an_account(value):
        return f" in the {value} account"
    from othor.briefs import values as vals

    if vals.style_at_least(21) and (bucket := _bucket(value)):
        return bucket
    word = str(b.get("name") or "").strip()
    if not word or len(word.split()) > 2 or value.lower().endswith(word.lower()):
        return f" in {value}"
    return f" in the {value} {fmt.lower_first(word)}"


_RANGE_WORDS = ("over", "under", "above", "below", "more", "less", "up")


def _bucket(value: str) -> str:
    """A range part read after its number (figure style 21, #467): "Overdue amount over 90 days",
    "Overdue amount for 0–30 days", never "in Over 90 days"; "" for any other part."""
    first = value.split()[0].lower() if value.split() else ""
    if first in _RANGE_WORDS and any(c.isdigit() for c in value):
        return f" {fmt.lower_first(value)}"
    if (
        value[:1].isdigit()
        and any(c in value for c in "–-")
        and not value.replace(" ", "").isdigit()
    ):
        return f" for {value}"
    return ""


def _source_shown(spec: dict[str, Any], f: dict[str, Any], start: bool = True) -> str:
    """The source in a sentence (text version 2): its own name where the page knows it, else
    "your data", never its key ("policy_db")."""
    key = _source(spec, f)
    got = (_SOURCE_NAMES.get() or {}).get(key)
    if got:
        from othor.briefs import values as vals

        # a sentence opens with a capital ("The ERP has no churn status."; 100-night run,
        # 8 Dec 2026); nights made before keep "the ERP" (figure style 16)
        return fmt.upper_first(got) if start and vals.style_at_least(16) else got
    return "Your data" if start else "your data"


def _gap(g: dict[str, Any]) -> str:
    """A usual gap in plain words (text version 2): "every day", "every 7 days", "7 → 12 days"."""
    a, b = N.show(N.count(g["from"])), N.show(N.count(g["to"]))
    if a == b:
        return "every day" if a == "1" else f"every {a} days"
    return f"{a} → {b} days"


def _source(spec: dict[str, Any], f: dict[str, Any]) -> str:
    fam = f.get("family", "")
    if fam.startswith("entity:"):
        e = spec.get("probes", {}).get("entities", {}).get(fam.split(":", 1)[1], {})
        if e.get("source"):
            return str(e["source"])
    label = spec.get("metrics", {}).get(f["metric"], {}).get("source_label") or ""
    return str(label).split(" · ")[-1] if " · " in str(label) else str(label) or "your sources"


def owner(spec: dict[str, Any], f: dict[str, Any]) -> dict[str, str] | None:
    """The Ontology owner of the finding's area (name and role), the first by name."""
    from othor.engine.asks import owners_for

    names = owners_for(spec, f)
    for o in sorted(spec.get("owners", []), key=lambda o: o["name"]):
        if o["name"] in names:
            return {"name": o["name"], "role": o.get("role", "")}
    return None


def owners(spec: dict[str, Any], f: dict[str, Any]) -> list[dict[str, str]]:
    from othor.engine.asks import owners_for

    names = owners_for(spec, f)
    return [
        {"name": o["name"], "role": o.get("role", "")}
        for o in sorted(spec.get("owners", []), key=lambda o: o["name"])
        if o["name"] in names
    ]


def in_version_2(f: dict[str, Any]) -> bool:
    """Whether text version 2 words this finding differently from version 1: a step on one part,
    or a missing-records finding (its source, its gap). Every other finding keeps version 1."""
    det = f.get("detector")
    if v3() and det in ("cross_source", "changepoint"):  # version 3: singulars, whole counts
        return True
    return det == "missing_records" or (det == "changepoint" and bool(f.get("breakdown_value")))


def in_version_7(f: dict[str, Any]) -> bool:
    """Whether text version 7 (or figure style 11's figures) can word this finding differently:
    two numbers that stopped moving together, a step, a spread, a forecast breach's range."""
    return f.get("detector") in (
        "broken_relationship",
        "changepoint",
        "rising_variance",
        "forecast_breach",
    )


def in_version_4(f: dict[str, Any]) -> bool:
    """Whether text version 4 words this finding differently: two systems that differ, or a step
    on a bank account."""
    if f.get("detector") == "cross_source" and "count" not in (f.get("slots") or {}):
        return True
    return f.get("detector") == "changepoint" and _an_account(str(f.get("breakdown_value") or ""))


def in_version_5(f: dict[str, Any]) -> bool:
    """Whether text version 5 words this finding differently: two figures of one source."""
    sl = f.get("slots") or {}
    if f.get("detector") != "cross_source" or "count" in sl:
        return False
    return _side(str(sl.get("a", ""))) == _side(str(sl.get("b", "")))


def words(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Every text of one finding, as plain data; from text version 6 with its figures as tokens
    beside the texts (`tokens`)."""
    if not v6():
        return _words(f, spec)
    with figtrace.recording() as rec:
        out = _words(f, spec)
    got = figtrace.tokenise(out, rec)
    if got is not None:
        out["tokens"] = got
    return out


def _words(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    fn = _BY.get(f["detector"], _generic)
    out = {
        "version": SIDES_VERSION
        if v5() and in_version_5(f)
        else (
            PLAIN_VERSION
            if v4() and in_version_4(f)
            else (WORDS_VERSION if v3() else NAMED_VERSION)
            if named() and in_version_2(f)
            else TEXT_VERSION
        ),
        "label": LABELS.get(f["detector"], f["detector"]),
        "money": money_tag(f),
        "reasons": [],
        "measured": [],
        "rows": None,
        "settle": [],
        **fn(f, spec),
    }
    who = owners(spec, f)
    out["owners"] = who
    if out.get("question") and who:
        out["question"] = {"text": out["question"], "to": who}
    elif out.get("question"):
        out["question"] = {"text": out["question"], "to": []}
    return out


# --- per detector ------------------------------------------------------------------------------


def _entity_words(spec: dict[str, Any], f: dict[str, Any]) -> dict[str, Any]:
    """What an entity is called and what it does, from the Business Model (an insurer's partner
    banks issue policies; 24 Nov 2026). Without words: customers that invoice, as before."""
    fam = str(f.get("family", ""))
    e = (
        spec.get("probes", {}).get("entities", {}).get(fam.split(":", 1)[1], {})
        if fam.startswith("entity:")
        else {}
    )
    w = e.get("words") or {}
    return {
        "noun": w.get("noun") or "customer",
        "plural": w.get("plural") or "customers",
        "did": w.get("did") or "invoiced",
        "doing": w.get("doing") or "invoicing",
        "event": w.get("event") or "invoice",
        "own": bool(w),
    }


def breakdown_plural(spec: dict[str, Any], f: dict[str, Any]) -> str:
    """What a finding's breakdown entity is called, plural ("branches"), from the Business Model's
    entity words; "customers" without words or in a run sealed before figure style 16 (#302)."""
    return _breakdown_words(spec, f)[0]


def _breakdown_words(spec: dict[str, Any], f: dict[str, Any]) -> tuple[str, bool]:
    """(plural, whether they are the entity's own words) of a finding's breakdown (#302)."""
    from othor.briefs import values as vals

    if not vals.style_at_least(16):
        return "customers", False
    e = spec.get("probes", {}).get("entities", {}).get(str(f.get("breakdown") or ""), {})
    plural = (e.get("words") or {}).get("plural")
    return (str(plural), True) if plural else ("customers", False)


# #302 (figure style 16, owner 8 Dec 2026): "not a revenue figure" warns that an unmatched amount
# isn't revenue; it is said only where the amount is a sales one, read from the check's own names
# (its noun and tables, or the two numbers it compares): never for premiums or claims
_SALES = ("revenue", "sale", "order", "invoice", "billing", "dispatch")


def _sales_amount(f: dict[str, Any], spec: dict[str, Any]) -> bool:
    from othor.briefs import values as vals

    if not vals.style_at_least(16):
        return True
    sl = f.get("slots") or {}
    said = [sl.get(k) for k in ("noun", "left", "right", "right_table", "a", "b")]
    for r in spec.get("probes", {}).get("reconcile") or []:
        if r.get("key") == f.get("metric"):
            said += [r.get("noun"), r.get("text")]
            for m in (r.get("a"), r.get("b")):
                said += [m, (spec.get("metrics", {}).get(str(m)) or {}).get("name")]
    text = " ".join(str(x) for x in said if x).lower()
    return any(w in text for w in _SALES)


def _mismatch(f: dict[str, Any], spec: dict[str, Any]) -> str:
    return (
        "This is a mismatch between two systems, not a revenue figure."
        if _sales_amount(f, spec)
        else "This is a mismatch between two systems."
    )


def mismatch(f: dict[str, Any], spec: dict[str, Any]) -> str:
    """What a two-systems gap is, in one sentence ("This is a mismatch between two systems, not a
    revenue figure."): a brief card's grey line from brief rules 19 (#455)."""
    return _mismatch(f, spec)


def _missing(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    sl = f["slots"]
    src = _source_shown(spec, f) if named() else _source(spec, f)
    w = _entity_words(spec, f)
    if f["state"] == "measured":  # the group of active customers gone silent
        weeks = round(float(sl.get("gap_lengthened_weeks") or 0))
        v2 = named()
        their = (
            f"The gaps between their {fmt.plural(w['event']) if v3() else w['event'] + 's'}"
            if v2 and w["own"]
            else "Their reorder gaps"
        )
        gaps = (
            f" {their} lengthened for about {N.count(weeks)} weeks before they went quiet."
            if weeks >= 2
            else ""
        )
        rows = [
            [
                e["name"],
                _d(e.get("last")),
                f"{N.count(e['silent_days'])} d",
                (
                    _gap(e["gap_before"])
                    if v2
                    else f"{N.count(e['gap_before']['from'])} → {N.count(e['gap_before']['to'])} d"
                )
                if e.get("gap_before")
                else "",
                m12,
            ]
            for e, m12 in zip(
                f.get("evidence", []),
                money_col([e["last_12m"] for e in f.get("evidence", [])]),
                strict=True,
            )
        ]
        return {
            "title": (
                f"{N.count(sl['count'])} "
                + (
                    f"{w['noun']} still marked active hasn’t"
                    if sl["count"] == 1
                    else f"{w['plural']} still marked active haven’t"
                )
                + f" {w['did']} in {N.count(sl['quiet_days'])}+ days"
            ),
            "line": f"Together {money(sl['total_12m'])} over the last 12 months.{gaps}",
            "consequence": _quiet_consequence(f, sl)
            if v2
            else f"{money(sl['total_12m'])} a year outside view",
            "why_unseen": (
                f"{src} has no status for a {w['noun']} that goes quiet, so no row shows it."
                if w["own"]
                else f"{src} has no churn status. Customers don’t cancel; they stop ordering, so "
                "no row is created."
            ),
            "question": (
                f"Who looks after a {w['noun']} that’s still active but has gone quiet?"
                if w["own"]
                else "Who owns an account that hasn’t cancelled but has stopped buying?"
            ),
            "rows": {
                "headers": [
                    w["noun"].capitalize() if w["own"] else "Account",
                    f"Last {w['event']}",
                    "Silent",
                    "Usual gap" if v2 and w["own"] else "Reorder gap",
                    "Last 12 m",
                ],
                "rows": rows,
                "noun": w["plural"] if w["own"] else "accounts",
                "total": int(sl["count"]),
                "note": "No chart by design: these accounts produce no rows.",
            },
            "chart": False,
        }
    # one regular customer gone quiet: Not determinable
    name = sl.get("name") or (f.get("entities") or [""])[0]
    new = v3() and w["own"]  # version 3: the entity's own words (#182)
    settle_by = {
        "competitor": "Needs deal activity or a call",
        "on_hold": (
            f"Needs an answer from whoever looks after the {w['noun']}"
            if new
            else "Needs an answer from the account’s owner"
        ),
        "billing_moved": "Needs a customer list with tax ids",
    }
    reasons = []
    for r in f.get("reasons", []):
        chk = r.get("check") or {}
        if new and r.get("key") == "billing_moved" and chk.get("kind") != "same_identity":
            continue  # no tax-id column for these: the reason can't be told apart (#182)
        done = (
            "No new customer with the same GSTIN"
            if chk.get("kind") == "same_identity" and r.get("ruled_out")
            else (
                f"A newer customer shares the GSTIN: {', '.join(chk.get('found') or [])}"
                if chk.get("kind") == "same_identity" and chk.get("found")
                else settle_by.get(r["key"], "")
            )
        )
        reasons.append(
            {
                "text": r["text"][:1].upper() + r["text"][1:],
                "settle": done,
                "ruled_out": bool(r.get("ruled_out")),
            }
        )
    lo, hi = sl.get("min_days"), sl.get("max_days")
    med = N.show(N.count(sl.get("median_days", 0)))
    rhythm = "Every day" if med == "1" else f"Every {med} days"
    if lo is not None and hi is not None:
        rhythm += (
            f", gaps of {N.count(lo)}–{N.count(hi)} days"
            if v3()
            else f" ({N.count(lo)}–{N.count(hi)})"
        )
    if sl.get("years"):
        rhythm += f" over {N.number(sl['years']):.1} years"
    first = owner(spec, f)
    settle = []
    if first:
        settle.append(f"Ask {first['name']} (the question below)")
    settle.append("Or connect a deal list with activity dates; this finding re-runs tonight")
    settle.append(f"If it is a known pause, add it; Sweep stops flagging {name} until the end date")
    return {
        "title": f"{name} stopped {w['doing']} on {_d(sl.get('last'))}",
        "line": "The gap is measured. Why it happened can’t be told from the data Othor AI reads.",
        "consequence": "needs deal activity or a call",
        "why_unseen": (
            f"{src} has no status for a {w['noun']} that stops {w['doing']}, so no row shows it."
            if w["own"]
            else f"{src} has no status for a customer who stops ordering, so no row shows it."
        ),
        "question": (
            f"Has {name} moved its business elsewhere, or is it on hold?"
            if w["own"]
            else f"Have {_owns(name)} orders moved elsewhere, or are they on hold?"
        ),
        "measured": [
            [f"Last {w['event']}", _d(sl.get("last"))],
            ["Usual rhythm", rhythm],
            ["Gap now", f"{N.count(sl.get('gap_days', 0))} days"],
            ["Value at risk", money(f["money"]) if f.get("money") else ""],
        ],
        "reasons": reasons,
        "settle": settle,
        "chart": False,
    }


def _quiet_consequence(f: dict[str, Any], sl: dict[str, Any]) -> str:
    """Text version 2: no consequence that only repeats the card's money ("₹10.2 Cr a year
    outside view" beside ₹10.2 Cr); else the 12 months' total in plain words."""
    total = Decimal(str(sl["total_12m"]))
    if f.get("money") is not None and Decimal(str(f["money"])) == total:
        return ""
    return f"{money(total)} over the last 12 months"


def _slowest(f: dict[str, Any], sl: dict[str, Any]) -> str:
    """0.28.4 (100-night test): "now take 4.5 days, up from 4.6 days". The word follows the
    figures as they're written; the same figure says the times are scattered, not slower.
    0.45.1: "slowest" and "take" fit a time only; a share or a count gives the middle 80%
    now against before (ABG demo: "the slowest tenth still take about 100.0%")."""
    if sl.get("unit") not in ("days", "hours") and "p10_recent" in sl and "p10_prior" in sl:
        lo, lo0 = _units(f, sl["p10_recent"], sl["p10_prior"])
        hi, hi0 = _units(f, sl["p90_recent"], sl["p90_prior"])
        if v7() and (lo == hi or lo0 == hi0):  # #294: never "100% to 100%"
            now = f"now all at {lo}" if lo == hi else f"now runs from {lo} to {hi}"
            was = f"all at {lo0}" if lo0 == hi0 else f"from {lo0} to {hi0}"
            return f"The middle 80% {now}; before, {was}."
        return f"The middle 80% now runs from {lo} to {hi}, against {lo0} to {hi0} before."
    if _band_said(sl):  # figure style 21: both ends now and before, as the chart's band shows
        lo, hi, lo0, hi0 = _four(
            f, sl["p10_recent"], sl["p90_recent"], sl["p10_prior"], sl["p90_prior"]
        )
        return f"The middle 80% now take {lo} to {hi}, against {lo0} to {hi0} before."
    now, before = _units(f, sl["p90_recent"], sl["p90_prior"])
    if now == before:
        return f"The slowest tenth still take about {now}; the times in between scatter more."
    up = Decimal(str(sl["p90_recent"])) > Decimal(str(sl["p90_prior"]))
    return f"The slowest tenth now take {now}, {'up' if up else 'down'} from {before}."


def _band_said(sl: dict[str, Any]) -> bool:
    """A time's spread said as its middle 80% (figure style 21), when the run stored both ends."""
    from othor.briefs import values as vals

    keys = ("p10_prior", "p10_recent", "p90_prior", "p90_recent")
    return (
        vals.style_at_least(21)
        and sl.get("unit") in ("days", "hours")
        and all(k in sl for k in keys)
    )


def _four(f: dict[str, Any], *vs: Any) -> tuple[str, ...]:
    """Four figures shown together, as one group: one scale, one number of decimals."""
    from othor.briefs import values as vals

    unit = f.get("slots", {}).get("unit")
    dec = _PAIRED.get(unit or "", 1)
    return tuple(
        vals.member(unit, v, tuple(x for j, x in enumerate(vs) if j != i), said=True, decimals=dec)
        for i, v in enumerate(vs)
    )


def _variance(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    sl = f["slots"]
    sd0, sd1 = Decimal(sl["sd_prior"]), Decimal(sl["sd_recent"])
    ratio = sd1 / sd0 if sd0 else Decimal(0)
    if _band_said(sl):
        # figure style 21 (the demo review, 21 Dec 2026): the word follows the range the line
        # shows (middle 80%, slowest tenth to fastest), never the spread's hidden measure: on
        # 1 Nov "tripled" stood over 3.7–4.5 days → 3.2–4.9 days, which is about double
        w0 = Decimal(str(sl["p90_prior"])) - Decimal(str(sl["p10_prior"]))
        w1 = Decimal(str(sl["p90_recent"])) - Decimal(str(sl["p10_recent"]))
        ratio = w1 / w0 if w0 > 0 else ratio
    verb = "tripled" if ratio >= 3 else "doubled" if ratio >= 2 else "widened"
    metric = _name(spec, f["metric"])
    where = f" at {f['breakdown_value']}" if f.get("breakdown_value") else ""
    began = sl.get("since") or sl["started"]  # the first start reported, while it stays open
    return {
        "title": (
            f"{metric} spread{where} {verb} from {_d(began)} while the average held at "
            f"{_unit(f, sl['mean_recent'])}"
        ),
        "line": _slowest(f, sl),
        "consequence": "spread usually comes before complaints",
        "why_unseen": "Reports show the average, and the average has not moved.",
        "question": f"What changed in {_lower(metric)}{where} in the week of {_d(began)}?",
    }


def _pair(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    from othor.briefs import values as vals

    sl = f["slots"]
    a, b = (f.get("entities") or [f["metric"], ""])[:2]
    if vals.style_at_least(18) and f.get("metric") in (a, b):
        # #390: the pair's own order; a finding stores its entities sorted by name
        a, b = f["metric"], (b if f["metric"] == a else a)
    na, nb = _name(spec, a), _name(spec, b)
    v3 = "weeks_together" in sl  # broken relationship 3 (0.43.1); 1 and 2 keep their words
    when = (sl.get("since") or sl.get("break")) if v3 else sl["break"]
    weeks = sl["weeks_together"] if v3 else sl["weeks_before"]
    if when is None:  # 3: no break found, so no date (one used to slide a week every week)
        title = f"{na} and {_lower(nb)} have been drifting apart over recent weeks"
        question = f"What changed in {_lower(na)} over recent weeks?"
    else:
        title = (
            f"{na} tracked {_lower(nb)} for {N.count(weeks)} weeks, then decoupled on {_d(when)}"
        )
        question = f"What changed in {_lower(na)} in the week of {_d(when)}?"
    return {
        "title": title,
        "line": (
            (
                f"{na} and {_lower(nb)} {together_less(sl['r_before'], sl['r_after'])}. "
                if v7()
                else f"Correlation fell from {N.number(sl['r_before']):.2} to "
                f"{N.number(sl['r_after']):.2}. "
            )
            + f"{na} {_per(spec, b, nb)} is up {N.percent(sl['ratio_change'])}."
        ),
        "consequence": f"{money(sl['money_per_month'])} a month at the new ratio",
        "why_unseen": (
            f"{na} and {_lower(nb)} sit in different places; no report puts them side by side."
        ),
        "question": question,
    }


PER = {"metres": "per metre", "count": "per unit", "days": "per day"}


def _per(spec: dict[str, Any], metric: str, name: str) -> str:
    unit = spec.get("metrics", {}).get(metric, {}).get("unit")
    return PER.get(str(unit), f"per unit of {_lower(name)}")


def _singular(noun: str) -> str:
    return _one(noun)


def cross_sides(sl: dict[str, Any]) -> tuple[str, str, str, bool]:
    """(left side, right side, one right record, same source) of a keys cross-check, by source;
    when both tables are in the same source, by table ("issuance" and "collections"), never the
    same label twice (fixes 0.42.1)."""
    lt, _, ls = str(sl.get("left", "")).partition(" in ")
    rtab, _, rs = str(sl.get("right", "")).partition(" in ")
    lsrc = sl.get("left_source") or ls or lt
    rsrc = sl.get("right_source") or rs or rtab
    rtable = sl.get("right_table") or rtab
    rt = _singular(rtable or "match")
    same = bool(lsrc) and lsrc == rsrc and bool(lt) and bool(rtable) and lt != rtable
    if same:
        lsrc, rsrc = lt.replace("_", " "), str(rtable).replace("_", " ")
        rt = rt.replace("_", " ")
    else:  # #217: each source by the owner's own name where the page knows it; the run, the key
        names = _SOURCE_NAMES.get() or {}
        lsrc, rsrc = names.get(str(lsrc), lsrc), names.get(str(rsrc), rsrc)
    return str(lsrc), str(rsrc), rt, same


def _cross(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    sl = f["slots"]
    if "count" in sl:
        noun, n = sl.get("noun") or "records", int(sl["count"])
        lsrc, rsrc, rt, same = cross_sides(sl)
        from othor.briefs import values as vals

        # #302 (figure style 16): two tables of one source are named once, by what each holds
        # ("107 first premiums have no matching policy"), never "in first premiums … in policies"
        once = same and vals.style_at_least(16)
        lin, rin = ("", "") if once else (f" in {lsrc}", f" in {rsrc}")
        reasons = [
            f"The {rt} is late. Check the {N.count(n)} {noun} against open drafts in {rsrc}.",
            f"The {noun} were cancelled after the event, and {lsrc} was not updated.",
            f"The two systems mean different things by “{_singular(noun)}”.",
        ]
        ev = f.get("evidence", [])
        rows = [
            [e["key"], e.get("entity", ""), f"{N.count(e['days'])} d", v]
            for e, v in zip(ev, money_col([e["value"] for e in ev]), strict=True)
        ]
        return {
            "title": (
                f"{N.count(n)} {noun}{lin} have no matching {rt}{rin} after "
                f"{N.count(sl['lag_days'])} days"
            ),
            "line": (
                f"{money(f['money'])}"
                + (f" of {noun}" if once else f" in {lsrc}")
                + f" with no matching {rt}{rin} after {N.count(sl['lag_days'])} days. "
                + _mismatch(f, spec)
            ),
            "consequence": "Check in the source system before acting",
            "why_unseen": "Each system is consistent on its own and owned by a different team.",
            "question": f"Which system is right about these {N.count(n)} {noun}?",
            "reasons": [{"text": r, "settle": "", "ruled_out": False} for r in reasons],
            "rows": {
                "headers": [_singular(noun).capitalize(), "Customer", "Since", "Value"],
                "rows": rows,
                "noun": noun,
                "total": n,
                "note": None,
            },
            "gap": {"count": n, "value": money(f["money"]), "noun": noun, "rsrc": rsrc, "rt": rt},
        }
    period = sl.get("period", "")
    grain = sl.get("grain") or "month"
    when = (
        f"the last complete week ({_d(period)})"
        if grain == "week"
        else f"the last complete month ({_month(period)})"
    )
    a, b = str(sl.get("a", "")), str(sl.get("b", ""))
    same = v5() and _side(a) == _side(b)
    if same:  # version 5 (#253): one source, two numbers: what each is, then where
        named = _compared(f, spec)
        # two sources that read alike ("your MySQL database" twice): no "in", it would be one
        where = "" if _source_key(a) != _source_key(b) else f" in {_side(a)}"
        if named is not None:
            first, second = named
            sides = f"{first[:1].upper()}{first[1:]} and {_lower(second)}{where}"
        else:
            sides = f"Two figures{where}"
    elif v4() and _side(a) != _side(b):
        a, b = _side(a), _side(b)
        sides = f"{a[:1].upper()}{a[1:]} and {b}"
    else:
        sides = f"{a} and {b}"
    out: dict[str, Any] = {
        "title": f"{sides} differ by {_amount(f, spec, f['money'])} for {when}",
        "line": f"{_amount(f, spec, f['money'])} between the two for {when}. {_mismatch(f, spec)}",
        "consequence": "Check in the source system before acting",
        "why_unseen": "Each system is consistent on its own and owned by a different team.",
        "question": f"Which figure is right for {when}?",
        "reasons": [
            {"text": "One system books later than the other.", "settle": "", "ruled_out": False},
            {"text": "A correction was made in one system only.", "settle": "", "ruled_out": False},
            {"text": "The two define the measure differently.", "settle": "", "ruled_out": False},
        ],
    }
    # cross-source 2 (#335): kept open because tonight one source has no figure for the period
    gap = sl.get("not_compared")
    if f.get("status") == "open" and isinstance(gap, dict) and gap.get("period") == period:
        missing = f"No {gap['missing']} figure tonight, so it isn't compared."
        out["line"] = f"Last compared: {out['line']} {missing}"
    return out


def _nhg(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    sl = f["slots"]
    fall, rise = sl["fall"], sl["rise"]
    metric = _name(spec, f["metric"])
    month = _month(sl["period"])
    nxt = (dt.date.fromisoformat(sl["period"]).replace(day=28) + dt.timedelta(days=4)).replace(
        day=1
    )
    amount = _parts_amount(f, spec, (sl["net"], fall["change"], rise["change"]))
    out: dict[str, Any] = {
        # a money number only (the detector runs on money): its amounts by the one money rule
        "title": (
            f"{fall['name']} fell {_amount(f, spec, abs(Decimal(fall['change'])))}; "
            f"{rise['name']}’s rise hid it"
        ),
        "line": (
            f"{metric} moved {amount(sl['net'])} from {_month(sl['previous'])} to "
            f"{month}: {fall['name']} {amount(fall['change'])}, {rise['name']} "
            f"+{amount(rise['change'])}."
        ),
        # the close it endangers: the month now running (the brief counts the days to it)
        "consequence": f"{nxt:%B} close",
        "why_unseen": f"The headline hides it: the total moved only {amount(sl['net'])}.",
        "question": f"What changed for {fall['name']} customers in {month}?",
    }
    d = sl.get("drill") or {}
    if d.get("accounts"):
        from othor.briefs.title import drill_sentence

        said = drill_sentence(d)
        if said:
            out["line"] = f"{out['line']} {said}"
        out["rows"] = {
            "headers": ["Account", "Change", "Last invoice", "Status"],
            "rows": [
                [
                    a["name"],
                    ch,
                    _d(a.get("last")) if a.get("last") else "—",
                    _paused(a.get("paused")),
                ]
                for a, ch in zip(
                    d["accounts"], money_col([a["change"] for a in d["accounts"]]), strict=True
                )
            ],
            "noun": "accounts",
            "total": len(d.get("rows") or d["accounts"]),
            "note": None,
        }
    return out


def _paused(p: dict[str, Any] | None) -> str:
    """An account under a known pause (decided 6 Nov 2026): 'Paused · your answer, 30 Oct'."""
    if not p:
        return ""
    return "Paused" + (f" · your answer, {_d(p['answered_on'])}" if p.get("answered_on") else "")


def _concentration(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    sl = f["slots"]
    metric = _name(spec, f["metric"])
    names = sl.get("names") or []
    n = int(sl.get("top_n") or len(names))
    words_n = {2: "Two", 3: "Three", 4: "Four", 5: "Five"}.get(n, N.show(N.count(n)))
    # #302 (figure style 16): the breakdown's own word ("Four branches now hold …")
    who, own = _breakdown_words(spec, f)
    return {
        "title": (f"{words_n} {who} now hold {N.percent(sl['share_now'])} of the {_lower(metric)}"),
        "line": (
            f"Up from {N.percent(sl['share_start'])} in {_month(sl['start'])}: {', '.join(names)}."
        ),
        # #302 (owner, 8 Dec 2026): a breakdown with its own words isn't an order book
        "consequence": f"most of this number rests on these {words_n.lower()}"
        if own
        else "the order book's next invoices",
        "why_unseen": f"No report ranks {who} by their share of the {_lower(metric)}.",
        "question": (
            f"Is it a plan that {words_n.lower()} {who} hold {N.percent(sl['share_now'])} "
            f"of the {_lower(metric)}?"
        ),
    }


def _range_words(f: dict[str, Any], spec: dict[str, Any]) -> str:
    """'18–26 day', '3–5%', '₹30 L–₹45 L': the owner's range, as a title says it."""
    from othor.ontology.good_direction import range_text

    m = spec.get("metrics", {}).get(f["metric"], {}) or {"unit": f["slots"].get("unit")}
    text = range_text(m, f["slots"]["good_low"], f["slots"]["good_high"])
    return text[: -len(" days")] + " day" if text.endswith(" days") else text


def _step_title(f: dict[str, Any], spec: dict[str, Any], metric: str, up: bool) -> str:
    """A step's title; a number with a range (0.40) says where it went against it."""
    sl = f["slots"]
    week = _d(sl["change_week"])
    if sl.get("good_low") is not None and sl.get("outside_range"):
        return (
            f"{metric} at {_unit(f, sl['after'])}, {sl['outside_range']} its "
            f"{_range_words(f, spec)} range"
        )
    if sl.get("good_low") is not None and sl.get("good_news"):
        return f"{metric} came back inside its {_range_words(f, spec)} range in the week of {week}"
    return f"{metric} stepped {'up' if up else 'down'} in the week of {week}"


def _step(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    sl = f["slots"]
    # text version 2: a step on one part names it, so two parts' steps never read alike
    metric = _name(spec, f["metric"]) + (part(f, spec) if named() else "")
    up = Decimal(sl["after"]) > Decimal(sl["before"])
    return {
        "title": _step_title(f, spec, metric, up),
        "line": (
            _from_to(f, sl["before"], sl["after"])
            + f"{N.count(sl['weeks_held'])} weeks."
            # #138 (owner, 25 Nov 2026): a step from 0 has no share of its linked ₹ to read
            + (
                " The money at risk can't be sized: it started from 0."
                if sl.get("money_unsized")
                else ""
            )
        ),
        # 0.33.1: the line named no date ("It has held since"); it says the week the step began
        "consequence": f"it has held since the week of {_d(sl['change_week'])}",
        "why_unseen": (
            "Each week looks normal on its own; the step shows only against the weeks before."
        ),
        "question": f"What changed in {_lower(metric)} in the week of {_d(sl['change_week'])}?",
    }


_TOPS: ContextVar[dict[tuple[str, str], Decimal]] = ContextVar("chart_tops", default={})  # noqa: B039


@contextmanager
def chart_tops(tops: dict[tuple[str, str], Decimal]) -> Iterator[None]:
    """The largest figure each forecast breach chart of the night draws, by (number, grain)
    (`sweep_charts.breach_tops`): a breach's words and its chart are one group (figure style
    13). Set where the night's results are at hand: the night, and a page that writes a
    sealed night's words again."""
    token = _TOPS.set(dict(tops))
    try:
        yield
    finally:
        _TOPS.reset(token)


def _from_to(f: dict[str, Any], a: Any, b: Any) -> str:
    """A step's "From ₹63.6 L to ₹91.3 L, held for "; from text version 7 the same figure at both
    ends says it didn't change ("Unchanged at 100%, held for ", #294)."""
    ta, tb = _units(f, a, b)
    if v7() and ta == tb:
        return f"Unchanged at {ta}, held for "
    return f"From {ta} to {tb}, held for "


def _breach(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    sl = f["slots"]
    metric = _name(spec, f["metric"])
    if sl.get("kind") == "goal" and _goal_words():
        return _goal_breach(f, spec, metric)
    if sl.get("kind") == "goal":
        return {
            "title": (
                f"{metric} is tracking {money(sl['projection'])} against the "
                f"{money(sl['target'])} goal"
            ),
            "line": (
                f"{money(sl['to_date'])} to date plus the stored forecast for the rest of the "
                f"year: {money(sl['short_by'])} short by {_d(sl['by'])}."
                if sl.get("to_date")
                else f"The forecast for {_month(sl['by'])} is {money(sl['projection'])}."
            ),
            "consequence": f"the goal date, {_d(sl['by'])}",
            "why_unseen": "Each month looks close to plan; the shortfall shows only over the year.",
            "question": f"What would close the {money(sl['short_by'])} gap by {_d(sl['by'])}?",
        }
    when = f"the week of {_d(sl['period'])}" if sl.get("grain") == "week" else _month(sl["period"])
    side = "above" if f["direction"] == "up" else "under"
    from othor.briefs import values as vals

    unit = sl.get("unit")

    # figure style 13: one group with its chart's figures (the night's tested periods)
    top = None if f.get("breakdown_value") else _TOPS.get().get((f["metric"], sl.get("grain")))
    group = vals.breach_group(sl, top)

    def value(v: Any) -> str:  # in the number's own unit, as every page writes it (0.28.4)
        if group is not None:  # figure style 13: one group, the scale its chart is drawn in
            return vals.member(unit, Decimal(str(v)), group)
        return vals.text(unit, v)

    def spread(lo: Any, hi: Any) -> str:
        if group is not None:
            return vals.member_range(unit, Decimal(str(lo)), Decimal(str(hi)), group)
        return vals.text_band(unit, lo, hi)

    return {
        "title": (
            f"{metric} came in {N.percent(abs(Decimal(sl['share'])))} {side} its forecast for "
            f"{when}"
        ),
        "line": (
            f"{value(sl['actual'])} against the {value(sl['point'])} expected on "
            f"{_d(sl['forecast_as_of'])} (likely range {spread(sl['lower'], sl['upper'])})."
        ),
        "consequence": f"{when} closed outside its expected range",
        "why_unseen": "The forecast was stored before the period; reports show the actual alone.",
        "question": f"What made {_lower(metric)} {side} its range in {when}?",
    }


def _goal_words() -> bool:
    from othor.briefs import values as vals

    return vals.style_at_least(9)


def _goal_breach(f: dict[str, Any], spec: dict[str, Any], metric: str) -> dict[str, Any]:
    """A goal off its course in the goal's own unit and the one goal wording (figure style 9,
    0.48): "at today’s pace 47 d against the 45 d goal", never '₹47' for a goal in days and
    never "tracking"."""
    from othor.briefs import values as vals

    sl = f["slots"]
    unit = sl.get("unit") or (spec.get("metrics", {}).get(f["metric"]) or {}).get("unit")
    target = sl["target"]

    def amount(v: Any) -> str:
        return vals.goal_value(unit, v, like=target)

    side = "short" if sl.get("direction", "at_least") == "at_least" else "over"
    gap = amount(abs(Decimal(str(sl["short_by"]))))
    return {
        "title": f"{metric}: {vals.goal_words(unit, sl['projection'], target)}",
        "line": (
            f"{amount(sl['to_date'])} to date plus the stored forecast for the rest of the "
            f"year: {gap} {side} by {_d(sl['by'])}."
            if sl.get("to_date")
            else f"The forecast for {_month(sl['by'])} is {amount(sl['projection'])}."
        ),
        "consequence": f"the goal date, {_d(sl['by'])}",
        "why_unseen": "Each month looks close to plan; the shortfall shows only over the year.",
        "question": f"What would close the {gap} gap by {_d(sl['by'])}?",
    }


def _generic(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    metric = _name(spec, f["metric"])
    return {
        "title": f"{LABELS.get(f['detector'], f['detector'])} on {_lower(metric)}",
        "line": f"Money at stake: {money(f['money'])}." if f.get("money") else "",
        "consequence": "",
        "why_unseen": f"{metric} isn’t shown this way in any of your reports.",
        "question": None,
    }


_BY = {
    "missing_records": _missing,
    "rising_variance": _variance,
    "broken_relationship": _pair,
    "cross_source": _cross,
    "net_hiding_gross": _nhg,
    "concentration": _concentration,
    "changepoint": _step,
    "forecast_breach": _breach,
}
_CORE = frozenset(_BY) | frozenset(LABELS)

# Sweep always shows 12 checks (owner, 21 Nov 2026: "keep it always out of 12… if not activated
# show it as grey"): External Signals' check has its place even where it isn't on. Its words live
# here, apart from the core's LABELS, SHORT and CATCHES, which the website lists as the core checks.
OUTSIDE = "outside_moved"
OUTSIDE_WORDS = {
    "label": "Outside signal moved",
    "short": "External",  # "Ext" on its square (owner, 21 Nov 2026)
    "catches": "An outside number you linked moving beyond its usual range, and what it meant "
    "for yours",
}
PLUGIN_SHORT: dict[str, str] = {}  # a plug-in check's name on its square (register_words)


def short_of(detector: str) -> str:
    """A check's name on Sweep's squares: the owner's short name, a plug-in's own, or its label."""
    return SHORT.get(detector) or PLUGIN_SHORT.get(detector) or LABELS.get(detector, detector)


def has_words(detector: str) -> bool:
    """Whether a plug-in registered this detector's words (its feature is installed)."""
    return detector in _BY


def register_words(detector: str, label: str, fn: Any, short: str | None = None) -> None:
    """A plug-in detector's words (Advanced Intelligence, External Signals): its label in Sweep
    and a function (finding, spec) -> {title, line, consequence, why_unseen, question}, filled
    from the finding's computed slots only (non-negotiable 1). A core detector can't be taken."""
    if detector in _CORE:
        raise ValueError(f"detector {detector!r} is the core's")
    LABELS[detector] = label
    if short:  # its name on Sweep's check squares (owner, 21 Nov 2026)
        PLUGIN_SHORT[detector] = short
    _BY[detector] = fn


# --- Coverage and quiet night (5a, 5f, 10i) ----------------------------------------------------

RESULT_WORD = {
    "net_hiding_gross": "clean",
    "changepoint": "clean",
    "concentration": "steady",
    "rising_variance": "stable",
    "broken_relationship": "holding",
    "cross_source": "matched",
    "missing_records": "none new",
    "lead_lag": "none new",
    "bimodal_average": "single group",
    "process_artefact": "no pile-up",
    "forecast_breach": "in likely range",  # 0.50: never "in band" (#295's principle)
}

NEEDS = {
    "entity": "Needs a customer list with a status (a breakdown entity in your Business Model)",
    "reconcile": "Needs a rule saying which records should match across sources",
    "pair": "Needs two metrics that should move together",
    "threshold": "Needs an approval limit or another threshold",
    "distribution": "Needs a metric's per-order values",
    "forecast": "Starts as periods complete: each forecast is stored before its period",
}


def count(n: Any, unit: str) -> str:
    """'25 metrics', '1 pair', '139 customers'."""
    word = {"entities": "customers", "breakdowns": "breakdowns"}.get(unit, unit)
    if int(n) == 1:
        word = {"series": "series", "entities": "customer", "customers": "customer"}.get(
            unit, word[:-1] if word.endswith("s") else word
        )
    return f"{N.count(n)} {word}"


def checked(c: dict[str, Any], found: int) -> str:
    """What one detector checked tonight: '25 metrics · clean', '37 checks · 1 new'."""
    n = count(c["checked"], c["unit"])
    if c["status"] == "could_not_run":
        return NEEDS.get(c.get("needs") or "", "Could not run")
    if found:
        return f"{n} · {N.count(found)} new"
    return f"{n} · {RESULT_WORD.get(c['detector'], 'clean')}"


# What each detector tested, as one question (M15.3, the finding panel's Test tab): {metric} is
# the number's name, {breakdown} its breakdown, {period} the month tested. Code-written; no model.
TESTED = {
    "net_hiding_gross": "Is {period}’s flat total hiding {breakdown}s that moved in opposite "
    "directions?",
    "changepoint": "Did {metric} settle at a new level, and is the shift real?",
    "rising_variance": "Is the spread of {metric} widening while its average holds?",
    "broken_relationship": "Does {metric} still move with the number it used to follow?",
    "lead_lag": "Does {metric} lead another number, and has that lead changed?",
    "concentration": "Does {metric} now rest on fewer customers than before?",
    "missing_records": "Has someone who used to appear regularly in {metric} gone quiet?",
    "process_artefact": "Are values of {metric} bunching just under a limit?",
    "cross_source": "Do the same records still match across your two sources?",
    "bimodal_average": "Is the average of {metric} hiding two different groups?",
    "forecast_breach": (
        "Did {metric} land outside the likely range forecast before the period began?"
    ),
}
