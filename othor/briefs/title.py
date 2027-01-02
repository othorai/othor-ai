# SPDX-License-Identifier: Apache-2.0
"""The brief's words from computed values (docs/04 §9, 4h1). Template first: the brief is complete
without a model. Each clause is written only when the data makes it true.

- **Title:** from the top item. Net hiding gross: "South fell ₹1.4 Cr while West’s growth hid
  it", then, from its customer drill-down, "three accounts carry 70% of the drop" and "none has
  invoiced since 9 Oct" (the latest of their last invoices, only when each has been silent for
  two weeks or more by the end of the window). Under 70%
  explained, it says the rest is not determinable (4h1 B). Other detectors: the finding title.
- **Checks (4h1 D, E)**, run before the brief is made: a title has a number and a position
  (names a breakdown value or an account); Ask today is one question, for one named person.
- **Line:** what moved first, then what held (brief rules 19, owner 20 Dec 2026): the headline
  numbers outside their usual range, the bad way first, the two largest named in their tiles'
  own words (the second short) and the rest counted, then the numbers that held; never the
  headline's own number. With nothing outside its range, which stayed put: within their usual
  range, unchanged, or on track for their goal (brief rules 10; "on plan" before). Rules 10–18
  named only those, the headline's own too.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Any

from othor.core import fmt
from othor.core.numbers import N
from othor.engine.sweep_text import money

EXPLAINED = Decimal("0.70")
SILENT_DAYS = 14
WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
# a tile that stayed put; "within its usual range" is figure style 11's "in band" (#295)
ON_PLAN = ("in band", "within its usual range", "on track", "no change")


def _count(n: int, noun: str) -> str:
    return f"{WORDS.get(n, str(n))} {noun}{'' if n == 1 else 's'}"


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _drill_clauses(d: dict[str, Any]) -> str:
    accounts = d.get("accounts") or []
    if not accounts:
        return ""
    share = Decimal(str(d["share"]))
    out = f"{_count(len(accounts), 'account')} carry {N.percent(share)} of the drop"
    if share < EXPLAINED:
        return out + "; the rest is not determinable from current sources"
    # "none has invoiced since <the latest of their last invoices>", only when every one of them
    # has been silent for at least two weeks by the end of the window (else it says nothing)
    lasts = [a.get("last") for a in accounts]
    if all(lasts) and d.get("to"):
        latest = max(dt.date.fromisoformat(str(x)) for x in lasts)
        if (dt.date.fromisoformat(str(d["to"])) - latest).days >= SILENT_DAYS:
            out += f" and none has invoiced since {fmt.day_month(latest)}"
    return out


TITLE_MAX = 170  # longer than this, a known pause goes first in Situation instead


def paused_note(d: dict[str, Any]) -> str:
    """'one is Skarfab’s known pause to 1 Dec' (decided 6 Nov 2026)."""
    ps = [a for a in d.get("accounts") or [] if a.get("paused")]
    if not ps:
        return ""
    names = _and([f"{a['name']}’s" for a in ps])
    if len(ps) == 1:
        until = fmt.day_month(dt.date.fromisoformat(ps[0]["paused"]["until"]))
        return f"one is {names} known pause to {until}"
    return f"{WORDS.get(len(ps), str(len(ps)))} are {names} known pauses"


def pause_sentence(d: dict[str, Any]) -> str:
    """For Situation and the finding's line: 'Skarfab is on a known pause to 1 Dec (your
    answer, 30 Oct).'"""
    out = []
    for a in d.get("accounts") or []:
        p = a.get("paused")
        if not p:
            continue
        until = fmt.day_month(dt.date.fromisoformat(p["until"]))
        said = f"{a['name']} is on a known pause to {until}"
        if p.get("answered_on"):
            said += f" (your answer, {fmt.day_month(dt.date.fromisoformat(p['answered_on']))})"
        out.append(said + ".")
    return " ".join(out)


def headline(items: list[dict[str, Any]]) -> str:
    if not items:
        return ""
    top = items[0]
    sl = top.get("slots") or {}
    if top["detector"] == "net_hiding_gross" and sl.get("fall") and sl.get("rise"):
        fall, rise = sl["fall"], sl["rise"]
        head = (
            f"{fall['name']} fell {money(abs(Decimal(str(fall['change']))))} "
            f"while {rise['name']}’s growth hid it"
        )
        d = sl.get("drill") or {}
        tail = _drill_clauses(d)
        note = paused_note(d)
        if tail and note and len(f"{head}; {tail}; {note}.") <= TITLE_MAX:
            return f"{head}; {tail}; {note}."
        return f"{head}; {tail}." if tail else f"{head}."
    t = str((top.get("text") or {}).get("title") or "")
    return t if t.endswith(".") else t + "."


# What changed leads the title (owner, 16 Nov 2026), as it leads the email subject (M15.7d): the
# same top finding had titled every brief for five days
CHANGED = ("New", "Worse", "Came back")


def lead_headline(ranked: list[dict[str, Any]]) -> str:
    """The highest-ranked finding that changed tonight (New, Worse, Came back) titles the brief;
    when none did, the top one does, with how long it has been open."""
    if not ranked:
        return ""
    from othor.briefs import rules
    from othor.briefs.rank import good_news

    if rules.at_least(13):  # 0.51: the one lead rule, its lead already item 1 (#315)
        from othor.night_facts import choose_lead

        top, changed = choose_lead(ranked)
        top = top or ranked[0]
        if changed:
            return headline([top])
        joint = ". Latest:" if rules.at_least(21) and _newer_period(top) else ":"
        age = N.count(int(top.get("days_open") or 1))
        return f"Still open, day {age}{joint} {headline([top])}"
    pool = ranked
    if rules.at_least(7) and any(not good_news(f) for f in ranked):
        pool = [f for f in ranked if not good_news(f)]  # good news never titles (rules 7)
    lead = next((f for f in pool if str(f.get("change") or "").startswith(CHANGED)), None)
    if lead is not None:
        return headline([lead])
    days = int(ranked[0].get("days_open") or 1)
    return f"Still open, day {N.count(days)}: {headline(ranked)}"


def _newer_period(f: dict[str, Any]) -> bool:
    """A forecast breach first found before the period its words now name began or ended: it has
    moved on to a newer week or month (#561: "Still open, day 33: … for the week of 21 Dec")."""
    from othor.engine.forecast.ets import next_periods

    sl = f.get("slots") or {}
    first = str((f.get("first_seen") or {}).get("date") or "")
    if f.get("detector") != "forecast_breach" or not sl.get("period") or not first:
        return False
    after = next_periods(dt.date.fromisoformat(sl["period"]), str(sl.get("grain") or "week"), 1)[0]
    return dt.date.fromisoformat(first) < after


# the prefix `lead_headline` puts before an unchanged top item (#164: the Situation compares
# the title without it)
STILL_OPEN = re.compile(r"^Still open, day [\d,]+(?:: |\. Latest: )")


def check_title(t: str, items: list[dict[str, Any]]) -> list[str]:
    """4h1 D: a label, or a number with no position, fails."""
    if not re.search(r"[₹$%]|\d+(\.\d+)?\s*(Cr|L|K|M|B|d|days)\b", t):  # ₹ or $ (M15.6)
        return ["label"]
    named = set()
    for f in items:
        sl = f.get("slots") or {}
        named |= {str(x) for x in f.get("entities") or []}
        for k in ("fall", "rise"):
            if sl.get(k):
                named.add(str(sl[k]["name"]))
        named |= {a["name"] for a in (sl.get("drill") or {}).get("accounts", [])}
        if f.get("breakdown_value"):
            named.add(str(f["breakdown_value"]))
    if not any(n and n in t for n in named):
        return ["no position"]
    return []


def check_ask(a: dict[str, Any]) -> list[str]:
    """4h1 E: one question, answerable today, for one named person."""
    if not a.get("to"):
        return ["no owner"]
    q = a.get("text", "").count("?")
    if q == 0:
        return ["not a question"]
    if q > 1:
        return ["more than one"]
    return []


def _owner_of(owners: list[dict[str, Any]], area: str) -> dict[str, Any] | None:
    return next((o for o in owners if area in (o.get("areas") or [])), None)


# 0.28.4 (owner, 19 Nov 2026): whom to ask, even before a team is set up: a plain role from the
# number's area (and where it happened), worked out by code
ROLE_OF_AREA = {
    "Sales": "your sales head",
    "Collections": "whoever runs collections",
    "Operations": "your operations head",
    "Finance": "your finance head",
    "Customers": "your account managers",
}
ROLE_OF_DETECTOR = {
    "missing_records": "your account managers",
    "concentration": "your sales head",
    "cross_source": "whoever keeps your books",
}


def role_for(item: dict[str, Any], spec: dict[str, Any] | None) -> str:
    """'your sales head for South'; 'whoever looks after dispatch time' when nothing better."""
    m = ((spec or {}).get("metrics") or {}).get(str(item.get("metric") or "")) or {}
    role = ROLE_OF_AREA.get(str(m.get("area") or "")) or ROLE_OF_DETECTOR.get(
        str(item.get("detector") or "")
    )
    if not role:
        name = str(m.get("name") or "").strip()
        role = f"whoever looks after {fmt.lower_first(name)}" if name else ""
    where = str(item.get("breakdown_value") or "").strip()
    return f"{role} for {where}" if role and where else role


def ask_today(
    items: list[dict[str, Any]],
    owners: list[dict[str, Any]],
    spec: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    got = _ask_today(items, owners)
    if got is not None and not got.get("to") and not got.get("role"):
        got = {**got, "role": role_for(items[0], spec)}
    return got


def _ask_today(items: list[dict[str, Any]], owners: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not items:
        return None
    top = items[0]
    drill = (top.get("slots") or {}).get("drill") or {}
    # only the accounts with no explanation: never one under a known pause (6 Nov 2026)
    accounts = [a["name"] for a in drill.get("accounts") or [] if not a.get("paused")]
    if accounts and Decimal(str(drill.get("share", 0))) >= EXPLAINED:
        who = _owner_of(owners, "customer")
        if who is not None:
            return {
                "text": f"Have {_and(accounts)} moved orders elsewhere, or are they on hold?",
                "to": who["name"],
                "role": who.get("role", ""),
            }
    q = (top.get("text") or {}).get("question") or {}
    to = (q.get("to") or [{}])[0]
    if not q.get("text"):
        return None
    return {"text": q["text"], "to": to.get("name"), "role": to.get("role", "")}


def _on_plan(tiles: list[dict[str, Any]], names: dict[str, str]) -> list[str]:
    return [
        names.get(t["metric"], t["label"])
        for t in tiles
        if any(t["comparison"]["text"].startswith(w) for w in ON_PLAN) and not t.get("stale")
    ]


def _sentence(names: list[str]) -> list[str]:
    """The first name as written; the rest lower case unless an acronym (DSO)."""
    return [n if i == 0 else fmt.lower_first(n) for i, n in enumerate(names)]


# brief rules 10 (0.47.1, ABG run #0329): a headline number that stayed put is said by what it
# did, not "on plan", which read as a goal beside a goal row saying Off track: inside its usual
# weekly range, unchanged on the period before, or on track for its goal
STEADY = {
    "in band": ("within its usual range", "within their usual range"),
    "within its usual range": ("within its usual range", "within their usual range"),
    "no change": ("unchanged", "unchanged"),
    "on track": ("on track for its goal", "on track for their goals"),
}


def _steady(tiles: list[dict[str, Any]], names: dict[str, str]) -> str:
    """'On-time delivery and freight per litre are within their usual range; dispatch time is
    unchanged': each headline number that stayed put, grouped by what it did, in tile order."""
    groups: dict[str, list[str]] = {}
    for t in tiles:
        text = t["comparison"]["text"]
        kind = next((w for w in ON_PLAN if text.startswith(w)), None)
        if kind is not None and not t.get("stale"):
            groups.setdefault(kind, []).append(names.get(t["metric"], t["label"]))
    parts, first = [], True
    for kind, got in groups.items():
        said = [n if first and i == 0 else fmt.lower_first(n) for i, n in enumerate(got)]
        first = False
        one, many = STEADY[kind]
        parts.append(f"{_and(said)} {'is ' + one if len(got) == 1 else 'are ' + many}")
    return "; ".join(parts)


def steady_lead(tiles: list[dict[str, Any]]) -> str:
    """The quiet brief's lead when every headline number stayed put (rules 10)."""
    kinds = {next((w for w in ON_PLAN if t["comparison"]["text"].startswith(w)), "") for t in tiles}
    one, many = STEADY[kinds.pop()] if len(kinds) == 1 else ("steady", "steady")
    if len(tiles) == 1:
        return f"The headline number is {one}. "
    return f"All {N.count(len(tiles))} headline numbers are {many}. "


MOVERS_NAMED = 2  # brief rules 19: at most two moves named, the rest counted
HELD_NAMED = 2  # and at most two numbers that held


def _outside(t: dict[str, Any]) -> bool:
    """A tile outside its usual range, by the tile's own computed words: never one a known
    pattern explains (`muted`, its week named on the tile) or one whose source is stale."""
    c = t.get("comparison") or {}
    return (
        c.get("kind") == "band"
        and not str(c.get("text") or "").startswith(ON_PLAN)
        and t.get("role") != "muted"
        and not t.get("stale")
    )


def _held(t: dict[str, Any]) -> bool:
    text = str((t.get("comparison") or {}).get("text") or "")
    return text.startswith(ON_PLAN) and not t.get("stale")


def _move_size(t: dict[str, Any]) -> Decimal:
    """How far a tile sits outside its usual range, for ordering only: its distance from the
    nearer edge over that edge (over the half-width when the edge is zero), read from the
    tile's own sparkline (its last point and band, as `tiles._chart` drew them). Never shown."""
    if not t.get("chart"):
        return Decimal(0)
    from othor.engine.finding_charts import load

    spec = load(t["chart"])
    if spec.band is None or not spec.series or not spec.series[0].points:
        return Decimal(0)
    when, v = spec.series[0].points[-1]
    lo = next((y for d, y in spec.band.lower if d == when), None)
    hi = next((y for d, y in spec.band.upper if d == when), None)
    if lo is None or hi is None or v is None:
        return Decimal(0)
    low, high, val = Decimal(str(lo)), Decimal(str(hi)), Decimal(str(v))
    edge = high if val > high else low
    gap = abs(val - edge)
    if edge:
        return gap / abs(edge)
    half = (high - low) / 2
    return gap / half if half else gap


def _moved_then_held(tiles: list[dict[str, Any]], names: dict[str, str]) -> str:
    """'Freight per case is 34% above its usual range and gross margin 1.9 points below; 2 more
    moved; cases shipped holds.' (brief rules 19, owner 20 Dec 2026): what moved first, the bad
    way before the good, the largest moves against their usual range first (ties in tile
    order), in the tile's own words (the second in their short form, `tiles.range_words`); then
    what held, briefly. `tiles` never holds the headline's own number."""
    order = {id(t): i for i, t in enumerate(tiles)}
    # bad-way moves first (the tile's own role: green is the good way), then the good ones
    movers = sorted(
        (t for t in tiles if _outside(t)),
        key=lambda t: (t.get("role") == "positive", -_move_size(t), order[id(t)]),
    )
    if not movers:
        said = _steady(tiles, names)
        return f"{said}." if said else ""
    first = movers[0]
    out = f"{names.get(first['metric'], first['label'])} is {first['comparison']['text']}"
    if len(movers) > 1:
        t = movers[1]
        name = fmt.lower_first(names.get(t["metric"], t["label"]))
        short = t["comparison"].get("short")
        out += f" and {name} {short}" if short else f" and {name} is {t['comparison']['text']}"
    more = len(movers) - MOVERS_NAMED
    if more > 0:
        out += f"; {N.show(N.count(more))} more moved"
    held = [t for t in tiles if _held(t)]
    if held:
        if len(held) <= HELD_NAMED:
            kept = [fmt.lower_first(names.get(t["metric"], t["label"])) for t in held]
            out += f"; {_and(kept)} {'holds' if len(held) == 1 else 'hold'}"
        elif len(movers) + len(held) == len(tiles):
            out += "; the rest hold"
        else:
            out += f"; {N.show(N.count(len(held)))} others hold"
    return out + "."


def lead_metric(ranked: list[dict[str, Any]]) -> str | None:
    """The number the brief's headline is about: the lead `lead_headline` titles (rules 13)."""
    if not ranked:
        return None
    from othor.night_facts import choose_lead

    top = choose_lead(ranked)[0] or ranked[0]
    return str(top.get("metric") or "") or None


def line(tiles: list[dict[str, Any]], names: dict[str, str], lead: str | None = None) -> str:
    """The grey line under the headline. From brief rules 19 (owner, 20 Dec 2026) what moved
    first, then what held, never the headline's own number (`lead`); rules 10–17 named only the
    numbers that stayed put, the headline's own among them."""
    from othor.briefs import rules

    if rules.at_least(19):
        return _moved_then_held([t for t in tiles if not lead or t.get("metric") != lead], names)
    if rules.at_least(10):
        said = _steady(tiles, names)
        return f"{said}." if said else ""
    ok = _sentence(_on_plan(tiles, names))
    if not ok:
        return ""
    return f"{_and(ok)} {'is' if len(ok) == 1 else 'are'} on plan."


def quiet_title(tiles: list[dict[str, Any]], names: dict[str, str]) -> str:
    from othor.briefs import rules

    ok = _sentence(_on_plan(tiles, names))
    if ok and len(ok) == len(tiles) and rules.at_least(10):
        return f"{_steady(tiles, names)}; nothing significant came up."
    if ok and len(ok) == len(tiles):
        verb = "is" if len(ok) == 1 else "are"
        return f"{_and(ok)} {verb} on plan; nothing significant came up."
    # Morning Brief 2.4 (owner, 20 Nov 2026): said plainly; the updates from the numbers follow
    return "Nothing significant came up."


def still_open_title(rows: list[dict[str, Any]]) -> str:
    """A quiet day with items still open from before (owner, 21 Nov 2026): nothing new came up,
    and how many are still open, the largest first. `rows`: {title, day} by money, largest
    first; `day` is how long the item has been open."""
    days = int(rows[0]["day"])
    span = f"{N.count(days)} day{'s' if days != 1 else ''}"
    # owner, 24 Nov 2026 (option B): the count and how long, not the largest item's whole title
    # ("…held at 4.3 days, day 45" read as one measurement); the items are listed below
    if len(rows) == 1:
        return f"Nothing new came up; 1 item from last week is still open, for {span}."
    n = N.show(N.count(len(rows)))
    return f"Nothing new came up; {n} items from last week are still open, the largest for {span}."


def drill_sentence(d: dict[str, Any]) -> str:
    """The same clauses as a finding's line (10h): "Three accounts carry 72% of the drop. None
    has invoiced since 9 Oct." Each sentence only when the data makes it true."""
    c = _drill_clauses(d)
    if not c:
        return ""
    c = c.replace(" and none has invoiced since ", ". None has invoiced since ")
    c = c.replace("; the rest is not determinable", ". The rest is not determinable")
    pause = pause_sentence(d)
    return c[:1].upper() + c[1:] + "." + (f" {pause}" if pause else "")
