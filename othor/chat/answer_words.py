# SPDX-License-Identifier: Apache-2.0
"""Home's Questions for you answered in words (0.43, #204: "the approval limit is ₹2,00,000 on
expenses" ended in "can only be left for now", and its Sweep check stayed off).

The owner's line is read by code against the questions waiting (no model, no rows):
- an approval limit: the ₹ figure from the owner's own digits, on the amounts they name
  (catalogue_search: "expenses" → expenses.amount);
- a customer list: the table they name, its status column, and which status means active, in
  their words ("status = Active means active");
- records that should match: the two tables they name and the key they share by name;
- key customers they name (C0039, C0033, C0051): saved as customers in the Business Model.

Each answer becomes the question's choice (the same records `othor.home.answers` writes), shown
for Apply; Apply marks the question answered and its Sweep check runs from tonight. When one fact
is missing, Othor AI asks for just that one, with chips built by code from the table names.
Names only: a value is never read (non-negotiable 3); figures only from the owner's words (1)."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from othor.core.numbers import N
from othor.ontology import service
from othor.ontology.catalogue_search import kind_word, parts, stem, tokens

MONEY = re.compile(
    r"(₹|\$|rs\.?|inr)?\s*(?<![A-Za-z0-9.])(\d[\d,]*(?:\.\d+)?)\s*"
    r"(lakhs?|lacs?|l|crores?|cr|k|thousand|millions?|m|billions?|b)?\b",
    re.I,
)
SCALE = {
    "lakh": Decimal(100000),
    "lakhs": Decimal(100000),
    "lac": Decimal(100000),
    "lacs": Decimal(100000),
    "l": Decimal(100000),
    "crore": Decimal(10000000),
    "crores": Decimal(10000000),
    "cr": Decimal(10000000),
    "k": Decimal(1000),
    "thousand": Decimal(1000),
    "million": Decimal(1000000),
    "millions": Decimal(1000000),
    "m": Decimal(1000000),
    "billion": Decimal(1000000000),
    "billions": Decimal(1000000000),
    "b": Decimal(1000000000),
}
AMOUNT_COL = re.compile(r"(amount|value|total|price|cost)", re.I)
ENTITY_TABLE = re.compile(r"(customer|dealer|part(y|ies)|account|client|distributor|buyer)", re.I)
STATUS_COL = re.compile(r"^(status|state|is_active|active|account_status|customer_status)$", re.I)
ACTIVE_SAID = re.compile(
    r"(?:\b[a-z_]+\s*(?:=|is|of)\s*)?[\"'“]?([A-Za-z][\w ]{0,30}?)[\"'”]?\s+means?\s+(?:a\s+)?"
    r"(?:customer\s+is\s+)?active",
    re.I,
)
KEY_CUSTOMERS = re.compile(
    r"\bkey (?:customers?|accounts?|clients?)\b[^:]*?(?:are|is|:)\s*(.+)", re.I
)
LIMIT_WORDS = re.compile(r"\b(approval|limit|threshold|cap|ceiling)\b", re.I)
LIST_WORDS = re.compile(
    r"\b(customer list|customers? (?:table|tab|sheet)|is our customer|active)\b", re.I
)
MATCH_WORDS = re.compile(r"\b(match|matches|reconcile|same records)\b", re.I)
NEEDS_OF_ITEM = "need"


@dataclass
class Read:
    """What the owner's line answered: the set after it, what code says about it, or the one
    missing fact as a question with chips (`ask`)."""

    items: list[dict[str, Any]] = field(default_factory=list)
    said: str = ""
    ask: dict[str, Any] | None = None
    changed: int = 0


def money(text: str) -> Decimal | None:
    """The money in the owner's words (₹2,00,000 · 5 lakh · ₹5 L · 2.5 Cr · $2M), or None."""
    best = None
    for m in MONEY.finditer(text or ""):
        cur, num, scale = m.group(1), m.group(2), (m.group(3) or "").lower()
        if not cur and scale in ("m", "b"):
            scale = ""  # "2,000 m" is metres: the letter alone is money only beside its sign
        if not cur and not scale and len(num.replace(",", "")) < 4:
            continue  # "C0039" or a small count is not a limit
        try:
            v = Decimal(num.replace(",", "")) * SCALE.get(scale, Decimal(1))
        except InvalidOperation:
            continue
        best = v if best is None else best
    return best


def _cat(s: Session) -> Any:
    from othor.ontology.compiler.catalog import load_catalog

    return load_catalog(s)


def _ref(src: str, schema: str, table: str) -> dict[str, str]:
    return {"source": src, "schema": schema, "table": table}


def _amount_targets(cat: Any) -> list[tuple[str, str, str, str]]:
    """(source, schema, table, column) for every amount-like number column, by name."""
    out = []
    for (src, schema, name), t in sorted(cat.tables.items()):
        for c in sorted(t.columns.values(), key=lambda c: c.name):
            if not c.personal and kind_word(c.kind) == "number" and AMOUNT_COL.search(c.name):
                out.append((src, schema, name, c.name))
    return out


def _entity_targets(cat: Any) -> list[tuple[str, str, str, str]]:
    out = []
    for (src, schema, name), t in sorted(cat.tables.items()):
        if not ENTITY_TABLE.search(name):
            continue
        st = next(
            (
                c.name
                for c in sorted(t.columns.values(), key=lambda c: c.name)
                if not c.personal and STATUS_COL.match(c.name)
            ),
            None,
        )
        if st:
            out.append((src, schema, name, st))
    return out


def _named(cat: Any, text: str) -> list[tuple[str, str, str]]:
    """Tables the words name (by a whole word of the name, with stems), in the order named."""
    toks = tokens(text)
    found = []
    for (src, schema, name), _t in sorted(cat.tables.items()):
        last = stem(parts(name)[-1]) if parts(name) else ""
        for i, tok in enumerate(toks):
            if tok == last:
                found.append((i, src, schema, name))
                break
    return [(s, sc, n) for _i, s, sc, n in sorted(found)]


# --- chips: the one missing fact, asked with choices built by code ----------------------------


def chips(s: Session, need: str, cat: Any = None) -> dict[str, Any] | None:
    """The question for a needs question the night found no answer for, and two to four chips
    (each fills the reply box with a sentence to finish), from table and column names."""
    cat = cat if cat is not None else _cat(s)
    if need == "threshold":
        opts = _amount_targets(cat)[:4]
        return {
            "question": "What's the approval limit, and on which amounts?",
            "chips": [
                {"label": f"{t} · {c}", "say": f"The approval limit on {t}.{c} is ₹"}
                for _s, _sc, t, c in opts
            ],
        }
    if need == "entity":
        opts = _entity_targets(cat)[:4]
        return {
            "question": "Which table is your customer list, and which status means active?",
            "chips": [
                {
                    "label": f"{t} · {c}",
                    "say": f"The {t} table is our customer list. {c} = Active means active",
                }
                for _s, _sc, t, c in opts
            ],
        }
    if need == "reconcile":
        pairs = []
        tabs = sorted(cat.tables.items())
        for i, ((s1, _a, n1), t1) in enumerate(tabs):
            for (s2, _b, n2), t2 in tabs[i + 1 :]:
                if s1 == s2:
                    continue
                shared = sorted(
                    c
                    for c in t1.columns
                    if c in t2.columns and re.search(r"_(id|no|num|number|code|ref)$", c)
                )
                if shared:
                    pairs.append((n1, n2, shared[0]))
        return {
            "question": "Which records should match between your sources, and on which number?",
            "chips": [
                {"label": f"{a} and {b} · {k}", "say": f"{a} and {b} match on {k}"}
                for a, b, k in pairs[:4]
            ],
        }
    return None


# --- reading the owner's line ------------------------------------------------------------------


def _threshold(cat: Any, text: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(the change, or the one missing fact as a question)."""
    limit = money(text)
    targets = _amount_targets(cat)
    named = {(s, sc, n) for s, sc, n in _named(cat, text)}
    hits = [x for x in targets if (x[0], x[1], x[2]) in named]
    said_col = [x for x in hits if x[3].lower() in text.lower()]
    hits = said_col or hits
    if limit is None:
        return None, {
            "question": "What is the approval limit, in rupees?",
            "chips": [
                {"label": f"{t} · {c}", "say": f"The approval limit on {t}.{c} is ₹"}
                for _s, _sc, t, c in (hits or targets)[:4]
            ],
        }
    if len(hits) != 1:
        return None, {
            "question": f"On which amounts is the {N.show(N.money(limit), scale='auto')} limit?",
            "chips": [
                {
                    "label": f"{t} · {c}",
                    "say": (
                        f"The approval limit on {t}.{c} is {N.show(N.money(limit), scale='auto')}"
                    ),
                }
                for _s, _sc, t, c in (hits or targets)[:4]
            ],
        }
    src, schema, table, col = hits[0]
    lim = format(limit.normalize(), "f")
    word = col.replace("_", " ")
    body = {
        "kind": "threshold",
        "text": (
            f"{table.capitalize()} {word} above {N.show(N.money(limit), scale='auto')} "
            "needs approval"
        ),
        "table": _ref(src, schema, table),
        "column": col,
        "limit": lim,
        "band": format((limit / 10).normalize(), "f"),
        "label": f"{word} limit",
    }
    return {"type": "rule", "key": f"threshold_{table}_{col}"[:80], "body": body}, None


def _entity(s: Session, cat: Any, text: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    named = [(a, b, c) for a, b, c in _named(cat, text) if ENTITY_TABLE.search(c)]
    targets = {(a, b, c): st for a, b, c, st in _entity_targets(cat)}
    hits = [n for n in named if n in targets]
    if len(hits) != 1:
        return None, chips(s, "entity", cat)
    src, schema, table = hits[0]
    status = targets[hits[0]]
    m = ACTIVE_SAID.search(text)
    active = [m.group(1).strip()] if m else []
    if not active:
        return None, {
            "question": f"Which {status} means a customer is active in {table}?",
            "chips": [
                {
                    "label": v,
                    "say": f"The {table} table is our customer list. {status} = {v} means active",
                }
                for v in ("Active", "Live", "Yes")
            ],
        }
    t = cat.tables[hits[0]]
    records = {(r.type, r.key): dict(r.body) for r in service.active(s)}
    bd = next(
        (
            (k, b)
            for (typ, k), b in sorted(records.items())
            if typ == "breakdown"
            and b.get("column")
            and b["column"].lower() in t.columns
            and ENTITY_TABLE.search(f"{k} {b.get('name', '')}")
        ),
        None,
    )
    if bd is None:
        return None, None
    key, bbody = bd
    metric = next(
        (
            k
            for (typ, k), b in sorted(records.items())
            if typ == "metric"
            and b.get("status", "active") == "active"
            and b.get("table")
            and b.get("unit", "inr") == "inr"
            and key in (b.get("breakdowns") or [])
        ),
        None,
    ) or next(
        (
            k
            for (typ, k), b in sorted(records.items(), key=lambda x: (_tsrc(x[1]) != src, x[0]))
            if typ == "metric"
            and b.get("status", "active") == "active"
            and isinstance(b.get("table"), dict)
            and b.get("unit", "inr") == "inr"
            and (cat.tables.get(_tkey(b["table"])) is not None)
            and str(bbody["column"]).lower() in cat.tables[_tkey(b["table"])].columns
        ),
        None,
    )
    if metric is None:
        return None, None
    body = {
        **bbody,
        "entity": {
            "table": _ref(src, schema, table),
            "metric": metric,
            "status_column": status,
            "active_values": active,
        },
    }
    return {"type": "breakdown", "key": key, "body": body, "metric": metric}, None


def _tsrc(body: dict[str, Any]) -> str:
    t = body.get("table")
    return str(t.get("source")) if isinstance(t, dict) else ""


def _tkey(ref: dict[str, Any]) -> tuple[str, str, str]:
    return (str(ref.get("source")), str(ref.get("schema")), str(ref.get("table")))


def _reconcile(
    s: Session, cat: Any, text: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    named = _named(cat, text)
    if len(named) < 2:
        return None, chips(s, "reconcile", cat)
    a, b = named[0], named[1]
    ta, tb = cat.tables[a], cat.tables[b]
    shared = sorted(
        c for c in ta.columns if c in tb.columns and re.search(r"_(id|no|num|number|code|ref)$", c)
    )
    said = [c for c in shared if any(stem(p) in tokens(text) for p in parts(c)[:-1])]
    keys = said or shared
    if not keys:
        return None, chips(s, "reconcile", cat)
    k = keys[0]
    date = next(
        (
            c.name
            for c in sorted(ta.columns.values(), key=lambda c: c.name)
            if kind_word(c.kind) == "date"
        ),
        None,
    )
    if date is None:
        return None, None
    noun = " ".join(parts(k)[:-1]) or k
    body = {
        "kind": "reconcile",
        "text": f"Every {noun} in {a[2]} is in {b[2]} within 30 days",
        "table": _ref(*a),
        "to": _ref(*b),
        "on": [[ta.columns[k].name, tb.columns[k].name]],
        "date": date,
        "days": 30,
        "label": f"{noun}s",
    }
    return {"type": "rule", "key": f"reconcile_{a[2]}_{b[2]}"[:80], "body": body}, None


def key_customers(text: str) -> list[str]:
    """The codes or names after "key customers are …", as the owner wrote them."""
    m = KEY_CUSTOMERS.search(text or "")
    if not m:
        return []
    raw = re.split(r",|\band\b|;", m.group(1))
    return [x.strip(" .") for x in raw if x.strip(" .")][:20]


def _need(it: dict[str, Any]) -> str:
    return str(it.get(NEEDS_OF_ITEM) or "")


def read(s: Session, items: list[dict[str, Any]], text: str) -> Read | None:
    """The set after the owner's line, read by code; None when code can't tell what it answers
    (the model reads it then)."""
    from othor.chat.questions import typed_option
    from othor.ontology.types import validate_body

    cat = _cat(s)
    out = copy.deepcopy(items)
    open_needs = {_need(i): i for i in out if _need(i)}
    r = Read(items=out)
    said: list[str] = []
    asks: list[dict[str, Any]] = []
    tries: list[tuple[str, Any]] = []
    if "threshold" in open_needs and (LIMIT_WORDS.search(text) or money(text) is not None):
        tries.append(("threshold", lambda: _threshold(cat, text)))
    if "entity" in open_needs and LIST_WORDS.search(text):
        tries.append(("entity", lambda: _entity(s, cat, text)))
    if "reconcile" in open_needs and MATCH_WORDS.search(text):
        tries.append(("reconcile", lambda: _reconcile(s, cat, text)))
    for need, fn in tries:
        change, ask = fn()
        it = open_needs[need]
        if change is None:
            if ask is not None:
                asks.append(ask)
                it["ask"] = ask  # the one missing fact, asked on the question itself
            continue
        try:
            body = validate_body(change["type"], change["body"])
        except ValueError:
            continue
        label = _label(need, change, body)
        opt = typed_option(change["type"], change["key"], body, label)
        it["options"] = [opt, *[o for o in it.get("options") or [] if o.get("key") != opt["key"]]]
        it["choice"], it["status"] = opt["key"], "changed"
        it.pop("ask", None)
        r.changed += 1
        said.append(f"{label}: ready to apply.")
    codes = key_customers(text)
    if codes:
        recs = [
            {
                "type": "customer",
                "key": "customer_" + re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_")[:60],
                "body": validate_body("customer", {"name": c, "code": c, "note": "Key customer"}),
            }
            for c in codes
        ]
        names = ", ".join(codes)
        out.append(
            {
                "id": f"k:{len(out) + 1}",
                "kind": "change",
                "text": "Add · Key customers",
                "before": "",
                "after": names,
                "lines": ["Saved in your Business Model as your key customers."],
                "effect": "Saved in your Business Model as your key customers.",
                "answer_type": "choice",
                "options": [{"key": "apply", "label": names, "note": "", "tag": None}],
                "choice": "apply",
                "status": "pick",
                "records": recs,
                "high_impact": False,
            }
        )
        r.changed += 1
        said.append(f"Your key customers {names}: ready to apply.")
    if not r.changed and not asks:
        return None
    if not r.changed and asks:
        r.ask = asks[0]
        r.said = asks[0]["question"]
        return r
    r.said = " ".join(said)
    if asks:
        r.ask = asks[0]
    return r


def _label(need: str, change: dict[str, Any], body: dict[str, Any]) -> str:
    if need == "threshold":
        return str(body.get("text") or "Approval limit")
    if need == "entity":
        e = body.get("entity") or {}
        t = (e.get("table") or {}).get("table", "")
        vals = " or ".join(e.get("active_values") or [])
        return f"Customer list: {t}, active when {e.get('status_column')} is {vals}"
    return str(body.get("text") or change["key"])
