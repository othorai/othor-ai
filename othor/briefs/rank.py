# SPDX-License-Identifier: Apache-2.0
"""Ranking (docs/04 §8), one function: money at stake × urgency × state weight.

Urgency from the consequence date (1.0 within 30 days, 0.6 within 90, 0.3 beyond or no date);
state weight Measured 1.0, Assessed High 1.0, Medium 0.7, Not determinable 0.8. Scores within
10% are a tie (decided 6 Nov 2026): Measured over Assessed over Not determinable, then the
earlier consequence date, then the larger money. Yesterday's items keep their place unless
their score moved by more than 10%, and (rules 2, #162) never above a finding new tonight or
with more at stake. Needs confirmation never enters; an item from a stale
source is never ranked first (4h1 C). Up to 4 items. Decimal throughout: the order is part of
the run.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from othor.briefs import consequence, rules

ITEMS = 4
STATE = {
    ("measured", None): Decimal("1.0"),
    ("assessed", "high"): Decimal("1.0"),
    ("assessed", "medium"): Decimal("0.7"),
    ("assessed", "low"): Decimal("0.5"),
    ("not_determinable", None): Decimal("0.8"),
}


def urgency(run_date: dt.date, when: dt.date | None) -> Decimal:
    if when is None:
        return Decimal("0.3")
    days = (when - run_date).days
    if days <= 30:
        return Decimal("1.0")
    if days <= 90:
        return Decimal("0.6")
    return Decimal("0.3")


def state_weight(f: dict[str, Any]) -> Decimal:
    conf = f.get("confidence") if f.get("state") == "assessed" else None
    return STATE.get((str(f.get("state")), conf), Decimal("0.5"))


def score(f: dict[str, Any], spec: dict[str, Any], run_date: dt.date) -> Decimal:
    c = consequence.of(f, spec, run_date)
    when = dt.date.fromisoformat(c["date"]) if c["date"] else None
    money = Decimal(str(f.get("money") or 0))
    return money * urgency(run_date, when) * state_weight(f)


def good_news(f: dict[str, Any]) -> bool:
    """A move the number's good direction reads as good news (0.40): no money at risk."""
    return bool((f.get("slots") or {}).get("good_news"))


def _story(f: dict[str, Any]) -> tuple[Any, ...] | None:
    """What a finding says, apart from the number it says it on (rules 16): its detector,
    breakdown, part, parts and window, and for a part hidden by another, which fell and which
    rose. None: a finding that tells its own story only (no parts named)."""
    if not f.get("entities"):
        return None
    sl = f.get("slots") or {}
    sides = tuple(str((sl.get(k) or {}).get("name") or "") for k in ("fall", "rise"))
    return (
        f["detector"],
        f.get("breakdown"),
        f.get("breakdown_value"),
        tuple(f.get("entities") or ()),
        tuple(f.get("window") or ()),
        sides,
        bool(sl.get("good_news")),
    )


def twins(
    findings: list[dict[str, Any]],
    spec: dict[str, Any],
    run_date: dt.date,
    keep: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Rules 16 (owner, 14 Dec 2026): two open findings that tell one story on two numbers take
    one place. Returns the findings left (in their order) and, for each one kept, the
    fingerprints that ride with it, the higher score first. `keep`: fingerprints never folded
    (a finding the owner added to the brief). Rules 1–15: every finding, nothing folded."""
    if not rules.at_least(16):
        return findings, {}
    keep = keep or set()
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for f in findings:
        k = _story(f)
        if k is not None and eligible(f) and f["fingerprint"] not in keep:
            groups.setdefault(k, []).append(f)
    also: dict[str, list[str]] = {}
    gone: set[str] = set()
    for group in groups.values():
        if len({f.get("metric") for f in group}) < 2:
            continue
        group = sorted(group, key=lambda f: (-score(f, spec, run_date), f["fingerprint"]))
        head, *rest = group
        rest = [f for f in rest if f.get("metric") != head.get("metric")]
        if rest:
            also[head["fingerprint"]] = [f["fingerprint"] for f in rest]
            gone |= {f["fingerprint"] for f in rest}
    return [f for f in findings if f["fingerprint"] not in gone], also


def eligible(f: dict[str, Any]) -> bool:
    return f.get("status") == "open" and f.get("state") != "needs_confirmation"


TIE = Decimal("0.10")  # decided 6 Nov 2026: scores within 10% are a tie
STATE_ORDER = {"measured": 0, "assessed": 1, "not_determinable": 2}


def rank(
    findings: list[dict[str, Any]],
    spec: dict[str, Any],
    run_date: dt.date,
    n: int = ITEMS,
    previous: list[dict[str, Any]] | None = None,
    *,
    split: bool = True,
) -> list[dict[str, Any]]:
    """Up to `n` items, in order:

    1. by score (money × urgency × state weight), newer first, then the fingerprint;
    2. scores within 10% of the top of their group are a tie, broken by the state (Measured,
       Assessed, Not determinable), then the earlier consequence date, then the larger money;
    3. an item in yesterday's brief keeps its place unless its score moved by more than 10%
       (from rules 2, never above a finding that ranks before it and is new tonight or has
       more at stake);
    4. an item from a stale source is never first;
    5. (rules 3, 0.40) good news ranks after every item with money at risk: it never keeps or
       takes a place above one, so it never titles the brief or asks today while one exists.
    """
    if split and rules.at_least(3) and any(good_news(f) for f in findings):
        risk = [f for f in findings if not good_news(f)]
        good = [f for f in findings if good_news(f)]
        ahead = rank(risk, spec, run_date, n, previous)
        return (ahead + rank(good, spec, run_date, n, split=False))[:n]
    scores = {f["fingerprint"]: score(f, spec, run_date) for f in findings if eligible(f)}

    def key(f: dict[str, Any]) -> tuple[Any, ...]:
        first = dt.date.fromisoformat(f["first_seen"]["date"])
        return (-scores[f["fingerprint"]], -first.toordinal(), f["fingerprint"])

    ordered = sorted((f for f in findings if eligible(f)), key=key)
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(ordered):
        top = scores[ordered[i]["fingerprint"]]
        j = i + 1
        while j < len(ordered) and scores[ordered[j]["fingerprint"]] >= top * (1 - TIE):
            j += 1
        out += sorted(ordered[i:j], key=lambda f: _tie(f, spec, run_date, ordered.index(f)))
        i = j
    out = _stable(out, scores, previous or [], n, run_date)
    if out and out[0].get("stale"):
        fresh = next((k for k, f in enumerate(out) if not f.get("stale")), None)
        if fresh is not None:
            out.insert(0, out.pop(fresh))
    return out[:n]


def _tie(f: dict[str, Any], spec: dict[str, Any], run_date: dt.date, at: int) -> tuple[Any, ...]:
    c = consequence.of(f, spec, run_date)["date"]
    return (
        STATE_ORDER.get(str(f.get("state")), 3),
        c or "9999-12-31",
        -Decimal(str(f.get("money") or 0)),
        at,
    )


def _stable(
    ordered: list[dict[str, Any]],
    scores: dict[str, Decimal],
    previous: list[dict[str, Any]],
    n: int,
    run_date: dt.date,
) -> list[dict[str, Any]]:
    """Yesterday's items keep their rank when their score moved by 10% or less; from rules 2,
    never above a finding new tonight or with more at stake that ranks before them."""
    keep: dict[int, dict[str, Any]] = {}
    by_fp = {p["fingerprint"]: p for p in previous}
    for f in ordered:
        p = by_fp.get(f["fingerprint"])
        if p is None or not p.get("score") or int(p["rank"]) > n:
            continue
        before = Decimal(str(p["score"]))
        if before and abs(scores[f["fingerprint"]] - before) <= abs(before) * TIE:
            slot = int(p["rank"]) - 1
            # a place past tonight's shorter list doesn't exist: the item is ranked afresh
            # (13 Nov 2026: reserving it left too few items for the places before it)
            if slot < len(ordered) and slot not in keep:
                keep[slot] = f
    out = _placed(ordered, keep)
    if not rules.at_least(2):
        return out
    # #162 (rules 2, 26 Nov 2026): a kept item never sits above a finding that ranks before it
    # tonight and is new tonight or has more at stake; it gives up its place, one at a time
    # until none does (the 46-day Coimbatore spread led 1 Nov over the new ₹1.4 Cr South fall)
    at = {f["fingerprint"]: i for i, f in enumerate(ordered)}

    def beats(x: dict[str, Any], k: dict[str, Any]) -> bool:
        fx, fk = x["fingerprint"], k["fingerprint"]
        return at[fx] < at[fk] and (_new(x, run_date) or scores[fx] > scores[fk])

    # #332 (rules 14, 0.53): another kept item takes a place back too when it has clearly more
    # at stake (past the 10% tie). The lead rule (0.51) stores the lead as item 1, so a smaller
    # item that led one night as Worse kept first place over a bigger one also kept (a sample,
    # 22 Nov); rules 2–13 only let an item that wasn't kept take a place back
    both = rules.at_least(14)

    def beats_kept(x: dict[str, Any], k: dict[str, Any]) -> bool:
        fx, fk = x["fingerprint"], k["fingerprint"]
        return both and at[fx] < at[fk] and scores[fx] > scores[fk] * (1 + TIE)

    while True:
        kept = {k["fingerprint"]: slot for slot, k in keep.items()}
        beaten = next(
            (
                (slot, x)
                for slot, k in sorted(keep.items())
                for x in out[slot + 1 :]
                if (beats_kept(x, k) if x["fingerprint"] in kept else beats(x, k))
            ),
            None,
        )
        if beaten is None:
            return out
        del keep[beaten[0]]
        if beaten[1]["fingerprint"] in kept:  # both are ranked afresh: the larger comes first
            del keep[kept[beaten[1]["fingerprint"]]]
        out = _placed(ordered, keep)


def _new(f: dict[str, Any], run_date: dt.date) -> bool:
    return str((f.get("first_seen") or {}).get("date") or "") == run_date.isoformat()


def _placed(ordered: list[dict[str, Any]], keep: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    rest = [f for f in ordered if f not in keep.values()]
    return [keep[slot] if slot in keep else rest.pop(0) for slot in range(len(ordered))]
