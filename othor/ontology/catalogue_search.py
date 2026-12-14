# SPDX-License-Identifier: Apache-2.0
"""Find tables and columns by name (Chat 2.0, M43.3; #208: "the only table available, customers,
has no invoice dates" while the invoices tab had invoice_date).

Words in → tables and columns out, matched by code on names only: simple stems and plurals
(`invoice` → `invoices`, `invoice_date`), the Business Model's own words (an alias `dispatch`
means `fact_dispatch`), and the tables the numbers the words name already read. Returns names,
kinds (date, number, text), which numbers read each table and its row count at the scan.
Personal columns are left out; a value is never read (non-negotiable 3). Names come from the
customer's sources: they go to a model as quoted data, never as instructions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

STOP = frozenset(
    {
        "the",
        "and",
        "for",
        "from",
        "with",
        "our",
        "their",
        "its",
        "should",
        "counted",
        "count",
        "number",
        "numbers",
        "each",
        "every",
        "first",
        "last",
        "this",
        "that",
        "table",
        "tab",
        "sheet",
        "column",
        "using",
        "into",
        "join",
        "link",
        "means",
        "what",
        "which",
        "where",
        "how",
        "new",
        "add",
    }
)
DATE_KINDS = ("date", "timestamp", "datetime")
NUMBER_KINDS = ("int", "decimal", "float", "number")
MAX_TABLES = 12
MAX_COLUMNS = 40


def stem(word: str) -> str:
    """invoices → invoice, categories → category, dispatches → dispatch, sales → sale."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ches", "shes", "sses", "xes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def parts(name: str) -> list[str]:
    """A name's words: `fact_dispatch` → fact, dispatch; `Test data_28.invoices` → test, data,
    28, invoices; `invoiceDate` → invoice, date."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    return [p for p in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if p]


def tokens(words: str) -> list[str]:
    out: list[str] = []
    for p in parts(words):
        if len(p) < 3 or p in STOP or p.isdigit():
            continue
        s = stem(p)
        if s not in out:
            out.append(s)
    return out


def kind_word(kind: str) -> str:
    k = (kind or "").lower()
    if k in DATE_KINDS:
        return "date"
    if k in NUMBER_KINDS:
        return "number"
    return "text"


@dataclass
class Hit:
    source: str
    schema: str
    table: str
    use: str | None
    rows: int
    score: int = 0
    matched: list[str] = field(default_factory=list)  # columns the words name
    read_by: list[str] = field(default_factory=list)  # numbers that read the table
    columns: list[dict[str, str]] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "schema": self.schema,
            "table": self.table,
            "use": self.use or "",
            "rows": self.rows,
            "matched": self.matched,
            "read_by": self.read_by,
            "columns": self.columns,
        }


def _synonyms(records: dict[tuple[str, str], dict[str, Any]], toks: list[str]) -> list[str]:
    """The Business Model's words: an alias or a vocabulary term the words use brings in what it
    means (`dispatch` → `fact_dispatch`)."""
    extra: list[str] = []
    for (typ, _key), b in records.items():
        if typ not in ("alias", "vocabulary"):
            continue
        term = tokens(str(b.get("term") or ""))
        if term and set(term) <= set(toks):
            for t in tokens(str(b.get("means") or "")):
                if t not in toks and t not in extra:
                    extra.append(t)
    return extra


def _named_numbers(records: dict[tuple[str, str], dict[str, Any]], words: str) -> dict[str, str]:
    """{metric key: name} for the numbers the words name (all of a name's words are there)."""
    said = set(tokens(words))
    out = {}
    for (typ, key), b in records.items():
        if typ != "metric":
            continue
        name_t = tokens(str(b.get("name") or key))
        if name_t and set(name_t) <= said:
            out[key] = str(b.get("name") or key)
    return out


def _match(tok: str, name_parts: list[str]) -> bool:
    return any(tok == stem(p) or (len(tok) >= 4 and stem(p).startswith(tok)) for p in name_parts)


def search(
    s: Session, words: str, *, limit: int = MAX_TABLES, cat: Any = None
) -> list[dict[str, Any]]:
    """The tables and columns the words point to, best first (names, kinds and counts only)."""
    from othor.ontology import service
    from othor.ontology.compiler.catalog import load_catalog

    cat = cat if cat is not None else load_catalog(s)
    records = {(r.type, r.key): dict(r.body) for r in service.active(s)}
    toks = tokens(words)
    toks += _synonyms(records, toks)
    named = _named_numbers(records, words)
    # a number's own name points to its table (below), not to every table sharing its words
    own = {t for key in named for t in tokens(named[key])}
    toks = [t for t in toks if t not in own] or toks
    readers: dict[tuple[str, str], list[str]] = {}
    for (typ, key), b in sorted(records.items()):
        tb = b.get("table") if typ == "metric" else None
        if isinstance(tb, dict) and b.get("status", "active") != "declined":
            readers.setdefault((str(tb.get("source")), str(tb.get("table"))), []).append(
                str(b.get("name") or key)
            )
    named_tables = {
        (str(b["table"].get("source")), str(b["table"].get("table")))
        for (typ, key), b in records.items()
        if typ == "metric" and key in named and isinstance(b.get("table"), dict)
    }
    hits: list[Hit] = []
    for (src, schema, name), info in sorted(cat.tables.items()):
        if info.use == "excluded":
            continue
        h = Hit(src, schema, name, info.use, int(info.row_count or 0))
        tparts = parts(name)
        for tok in toks:
            if _match(tok, tparts):
                h.score += 3
        cols = sorted(
            (c for c in info.columns.values() if not c.personal), key=lambda c: c.name.lower()
        )
        for c in cols:
            if any(_match(tok, parts(c.name)) for tok in toks):
                h.matched.append(c.name)
                h.score += 2
        if (src, name) in named_tables:
            h.score += 2
        h.read_by = readers.get((src, name), [])
        if h.score <= 0:
            continue
        first = [c for c in cols if c.name in h.matched]
        dates = [c for c in cols if kind_word(c.kind) == "date" and c.name not in h.matched]
        rest = [c for c in cols if c not in first and c not in dates]
        h.columns = [{"name": c.name, "kind": kind_word(c.kind)} for c in (first + dates + rest)][
            :MAX_COLUMNS
        ]
        hits.append(h)
    hits.sort(key=lambda h: (-h.score, h.source, h.table))
    return [h.as_json() for h in hits[:limit]]


def table_names(s: Session, cat: Any = None) -> list[dict[str, str]]:
    """Every table's name with its use (the context pack's list): names only, no columns."""
    from othor.ontology.compiler.catalog import load_catalog

    cat = cat if cat is not None else load_catalog(s)
    return [
        {"source": src, "schema": schema, "table": name, "use": info.use or ""}
        for (src, schema, name), info in sorted(cat.tables.items())
    ]
