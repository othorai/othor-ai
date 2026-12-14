# SPDX-License-Identifier: Apache-2.0
"""Link two tables in the chat (0.43, #209 #225: "Needs a source" stayed red while orders was
connected; the chat said it couldn't set up a join).

A number whose lines have no date of their own (order_items) is computed once they're linked
to a table that has one (orders, on order_id, by orders.order_date). Code finds the link from
names only (`plan_for`, from the number's own "needs" words, or `from_line`, from the owner's
"join order_items to orders on order_id"), checks every table and column exists and isn't
personal, and counts how many of the lines' keys are found on the other side (`match_share`:
two read-only distinct-key queries, counted in memory and dropped; never stored, never sent to a
model). The draft is a join rule and the number's definition, applied together by the owner
(non-negotiable 6); it always needs the owner's pick, since it changes a number."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from othor.core.numbers import N
from othor.ontology import service
from othor.ontology.catalogue_search import kind_word, parts, stem

KEY_SUFFIX = ("id", "no", "num", "number", "code", "key", "ref")
JOIN_WORDS = re.compile(r"\b(join|link|connect|match)\b", re.I)


@dataclass(frozen=True)
class Join:
    source: str
    fact: str  # the table without a date of its own (order_items)
    joined: str  # the table that has one (orders)
    on: tuple[tuple[str, str], ...]  # (fact column, joined column)
    date: str  # the joined table's date column (order_date)
    measure: str | None = None  # the fact's number column the number sums (line_cogs)

    @property
    def date_ref(self) -> str:
        return f"{self.joined}.{self.date}"

    def label(self) -> str:
        cols = ", ".join(a if a == b else f"{a} = {b}" for a, b in self.on)
        return f"{self.fact} linked to {self.joined} on {cols}, dated by {self.date_ref}"


def _table(cat: Any, source: str, name: str) -> Any:
    return next((t for (src, _sc, n), t in cat.tables.items() if src == source and n == name), None)


def _cols(t: Any) -> dict[str, Any]:
    return {c.name.lower(): c for c in t.columns.values() if not c.personal}


def _dates(t: Any) -> list[str]:
    """A table's date columns, its own business date first (orders → order_date)."""
    own = stem(t.name.split(".")[-1])
    ds = [c.name for c in _cols(t).values() if kind_word(c.kind) == "date"]
    return sorted(ds, key=lambda d: (not d.lower().startswith(own), d.lower()))


def _shared_keys(fact: Any, joined: Any) -> list[str]:
    """Key columns both tables have by name, the joined table's own key first (order_id)."""
    own = stem(joined.name.split(".")[-1])
    fc, jc = _cols(fact), _cols(joined)
    keys = [c for c in fc if c in jc and (c.rsplit("_", 1)[-1] in KEY_SUFFIX or c in KEY_SUFFIX)]
    return sorted(keys, key=lambda c: (not c.startswith(own), c))


def candidates(cat: Any, source: str, fact: str) -> list[Join]:
    """Tables in the same source the fact could be linked to for a date, best first: one that
    shares its own key with the fact (orders.order_id) and has a date."""
    f = _table(cat, source, fact)
    if f is None:
        return []
    out = []
    for (src, _sc, name), t in sorted(cat.tables.items()):
        if src != source or name == fact or t.use == "excluded":
            continue
        keys = _shared_keys(f, t)
        dates = _dates(t)
        if not keys or not dates:
            continue
        own = stem(name.split(".")[-1])
        rank = (not keys[0].startswith(own), name)
        out.append((rank, Join(source, fact, name, ((keys[0], keys[0]),), dates[0])))
    return [j for _r, j in sorted(out, key=lambda x: x[0])]


def _measure(t: Any, words: str) -> str | None:
    """The fact's number column the words name (COGS → line_cogs); None when not exactly one."""
    toks = {stem(p) for p in parts(words) if len(p) >= 3}
    nums = [
        c.name
        for c in _cols(t).values()
        if kind_word(c.kind) == "number" and c.name.lower().rsplit("_", 1)[-1] not in KEY_SUFFIX
    ]
    hits = [c for c in nums if any(stem(p) in toks for p in parts(c))]
    return hits[0] if len(hits) == 1 else None


def _named_tables(cat: Any, text: str) -> list[tuple[str, str]]:
    """(source, table) for the tables the text names, in the order it names them: a table's
    whole name, or its last part (`Test data_28.invoices` → invoices), as a word."""
    low = text.lower()
    found = []
    for (src, _sc, name), _t in sorted(cat.tables.items()):
        for n in {name.lower(), name.lower().split(".")[-1]}:
            m = re.search(rf"(?<![a-z0-9_]){re.escape(n)}(?![a-z0-9_])", low)
            if m:
                found.append((m.start(), src, name))
                break
    return [(src, name) for _pos, src, name in sorted(found)]


def plan_for(s: Session, key: str, cat: Any = None) -> Join | None:
    """The link a needs-a-source number is waiting for, from its own words ("order_items …
    without joining to orders"): None when it isn't a missing date, or nothing fits."""
    from othor.ontology.compiler.catalog import load_catalog

    rec = next((r for r in service.active(s, ["metric"]) if r.key == key), None)
    if rec is None or rec.body.get("status") != "needs_source" or rec.body.get("formula"):
        return None
    if cat is None:
        # 0.43.3 (the page budget): one catalogue read per request, however many numbers on
        # the Business Model page wait for a link (it was read once per number)
        cat = s.info.get("othor_join_catalog")
        if cat is None:
            cat = s.info["othor_join_catalog"] = load_catalog(s)
    words = f"{rec.body.get('needs') or ''}"
    named = _named_tables(cat, words)
    tb = rec.body.get("table") or {}
    if tb:
        named.insert(0, (str(tb.get("source")), str(tb.get("table"))))
    for src, fact in named:
        t = _table(cat, src, fact)
        if t is None or _dates(t):
            continue  # a table with its own date needs no link for one
        opts = candidates(cat, src, fact)
        wanted = {n for _s, n in named}
        opts.sort(key=lambda j: j.joined not in wanted)
        if opts:
            j = opts[0]
            measure = _measure(t, f"{rec.body.get('name') or ''} {words}")
            return Join(j.source, j.fact, j.joined, j.on, j.date, measure)
    return None


def from_line(cat: Any, text: str) -> Join | None:
    """The owner's "Join order_items to orders on order_id, using order_date", read by code:
    the first table named is the one without the date; columns checked by name."""
    if not JOIN_WORDS.search(text):
        return None
    named = _named_tables(cat, text)
    if len(named) < 2 or named[0][0] != named[1][0]:
        return None
    (src, fact), (_s2, joined) = named[0], named[1]
    f, j = _table(cat, src, fact), _table(cat, src, joined)
    if f is None or j is None:
        return None
    fc, jc = _cols(f), _cols(j)
    on_m = re.search(r"\bon\s+([A-Za-z_][A-Za-z0-9_]*)", text)
    date_m = re.search(r"\b(?:using|by|dated by|with)\s+([A-Za-z_][A-Za-z0-9_.]*)", text)
    key = on_m.group(1).lower() if on_m else None
    if key is None or key not in fc or key not in jc:
        shared = _shared_keys(f, j)
        key = shared[0] if shared else None
    if key is None:
        return None
    date = date_m.group(1).split(".")[-1].lower() if date_m else None
    dates = _dates(j)
    if date not in {d.lower() for d in dates}:
        date = dates[0].lower() if dates else None
    if date is None:
        return None
    date = next(d for d in dates if d.lower() == date)
    return Join(src, fact, joined, ((key, key),), date)


def match_share(ctx: Any, company_id: Any, cat: Any, j: Join) -> tuple[int, int] | None:
    """(keys found in the joined table, keys in the fact table), counted by code through two
    read-only distinct-key queries (the guarded SQL helpful questions use); the keys are counted
    in memory and dropped. None when a source can't be read now."""
    from othor.connectors.read import run
    from othor.engine.suggest_facts import _distinct_keys

    f, t = _table(cat, j.source, j.fact), _table(cat, j.source, j.joined)
    if f is None or t is None:
        return None
    try:
        left_rows, _n, _ms = run(
            ctx, company_id, cat, j.source, _distinct_keys(cat, f, j.on[0][0], None), {}
        )
        right_rows, _n, _ms = run(
            ctx, company_id, cat, j.source, _distinct_keys(cat, t, j.on[0][1], None), {}
        )
    except Exception:  # unreachable, or a scan that's out of date: said, not hidden
        return None
    left = {str(r[0]).strip() for r in left_rows} - {""}
    right = {str(r[0]).strip() for r in right_rows}
    return len(left & right), len(left)


def share_line(j: Join, counts: tuple[int, int] | None) -> str:
    noun = j.on[0][0].replace("_", " ")
    if counts is None or not counts[1]:
        return f"How many {noun}s match is counted when you apply it, from tonight's run."
    found, total = counts
    from decimal import Decimal

    pct = N.show(N.percent(Decimal(found) / Decimal(total)))
    return (
        f"{pct} of the {noun}s in {j.fact} are in {j.joined} "
        f"({N.count(found)} of {N.count(total)})."
    )


def changes_for(s: Session, j: Join, metric: str | None) -> list[dict[str, Any]]:
    """The draft: the join rule, and the number's definition through it (when there's a
    number and its column is known). Code-built bodies, checked against the catalogue."""
    from othor.ontology.compiler.catalog import load_catalog
    from othor.ontology.types import validate_body

    cat = load_catalog(s)
    f, t = _table(cat, j.source, j.fact), _table(cat, j.source, j.joined)
    assert f is not None and t is not None
    ref = {"source": j.source, "schema": f.schema, "table": j.fact}
    to = {"source": j.source, "schema": t.schema, "table": j.joined}
    cols = " and ".join(a for a, _b in j.on)
    rule = validate_body(
        "rule",
        {
            "kind": "join",
            "text": f"{j.fact} joins {j.joined} on {cols}",
            "table": ref,
            "to": to,
            "on": [list(p) for p in j.on],
        },
    )
    out: list[dict[str, Any]] = [
        {"op": "put", "type": "rule", "key": f"join_{j.fact}_{j.joined}"[:80], "body": rule}
    ]
    rec = next((r for r in service.active(s, ["metric"]) if r.key == metric), None)
    if rec is not None and j.measure:
        b = {k: v for k, v in rec.body.items() if k not in ("needs", "status")}
        body = validate_body(
            "metric",
            {
                **b,
                "status": "active",
                "table": ref,
                "measure": {"agg": "sum", "expr": {"col": j.measure}},
                "date": j.date_ref,
            },
        )
        out.append({"op": "put", "type": "metric", "key": rec.key, "body": body})
    return out


def need_words(j: Join) -> str:
    """The plain need on a red number's face: "Needs orders linked"."""
    return f"Needs {j.joined.split('.')[-1].replace('_', ' ')} linked"


def plain_need(name: str, j: Join) -> str:
    """One plain sentence, said once (#227): what's missing and what linking gives it."""
    lines = j.fact.split(".")[-1].replace("_", " ")
    other = j.joined.split(".")[-1].replace("_", " ")
    return (
        f"{name} isn't computed yet: the {lines} have no date of their own, so they need "
        f"linking to {other} to be counted by {j.date.replace('_', ' ')}."
    )


def draft(
    s: Session,
    company: Any,
    t: Any,
    j: Join,
    metric: str | None,
    *,
    actor: str,
    said: str | None = None,
    share: Any = None,
) -> Any:
    """The join as the chat's pending set (no model): the rule and the number through it, the
    match share counted by code, Apply for the owner. `said`: the owner's line, stored first
    (None from the panel's Link button). `share(join) -> (found, total) | None`."""
    from othor.chat import changes
    from othor.chat import service as chat
    from othor.chat.text import draft_lead
    from othor.core.events import record_event
    from othor.setup.models import ChatMessage

    last = chat.last_set(s, t)
    if said:
        s.add(ChatMessage(thread_id=t.id, role="user", text=said))
    drafted = changes_for(s, j, metric)
    counts = share(j) if share is not None else None
    items = []
    for n, c in enumerate(drafted, start=1):
        others = [x for x in drafted if x is not c]
        it = changes.item(s, company, n, c, also=others)
        if c["type"] == "rule":
            it["lines"] = [share_line(j, counts), *it.get("lines", [])]
            it["effect"] = " ".join(it["lines"])
        else:
            it["needs"] = [x["key"] for x in others]
            it["lines"] = [
                *it.get("lines", []),
                "Its first figures come from tonight's run.",
            ]
            it["effect"] = " ".join(it["lines"])
        it["high_impact"] = True  # it changes a number: always the owner's pick
        items.append(it)
    text = draft_lead(items) + (
        "" if metric and len(drafted) > 1 else f" {j.label().capitalize()}."
    )
    new = ChatMessage(
        thread_id=t.id,
        role="ai",
        text=text.strip(),
        proposal={"kind": "set", "items": items, "join": j.label()},
    )
    if last is not None:
        last.applied = True  # superseded
        last.proposal = {**(last.proposal or {}), "superseded": True}
    s.add(new)
    s.flush()
    record_event(
        s,
        actor=actor,
        action="othor_chat.drafted",
        object_type="chat_thread",
        object_id=t.id,
        after={
            "subject": t.subject,
            "guard": "code:join",
            "changes": len(items),
            "match": list(counts) if counts else None,
        },
    )
    return new
