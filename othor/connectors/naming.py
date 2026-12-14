# SPDX-License-Identifier: Apache-2.0
"""A source's plain name (0.26, M26.3; owner 18 Nov 2026): "Sales records (sales_dw)" reads
better than "sales_dw" in the chat's source tags and on Data sources.

The suggestion is built by code from what Othor AI already wrote about the source's tables at
the scan (each table's "looks like" label, "Invoices · amount, customer, date"): the "what it is"
part of its two largest tables that numbers come from (a table without a label: its name in
words, as the scan's rules say it). No new model call; with no labels, the connector's name. The
owner saves it (or types their own); nothing is renamed until they do (non-negotiable 6)."""

from __future__ import annotations

import re
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.connectors.models import Source, SourceTable
from othor.core.events import record_event

MAX = 80
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def plain(src: Source) -> str:
    return src.display_name or src.name


def words(src: Source) -> str:
    """A source in visible copy (0.49.2, People; 0.50, Dashboards): the owner's own name for it,
    else "your MySQL database" or "your spreadsheet", never its key ("erp_db")."""
    from othor.connectors import kinds

    if src.display_name:
        return str(src.display_name)
    if src.kind == "gsheets":
        return "your spreadsheet"
    return f"your {kinds.label(src.kind)} database"


# Home review #6 (owner, 7 Dec 2026; a principle, rule 10): no database key in plain copy. What a
# key's words are, when the owner gave no name: the parts that only say "database" go, a known
# system keeps its capitals ("erp_db" → "the ERP"), anything else is "the <words> database"
# ("sales_dw" → "the sales database"); a key with no words left is its kind ("the MySQL database")
_FILLER = frozenset(
    {
        "db",
        "dw",
        "dwh",
        "database",
        "data",
        "warehouse",
        "prod",
        "production",
        "live",
        "main",
        "replica",
        "ro",
        "readonly",
        "read",
        "schema",
        "app",
        "sql",
        "mysql",
        "pg",
        "postgres",
    }
)
_SYSTEMS = frozenset({"erp", "crm", "pos", "hr", "hrms", "wms", "mrp", "oms", "scm", "cms"})


def spoken(src: Source) -> str:
    """A source in a sentence: the owner's own name for it, else its key in plain words."""
    from othor.connectors import kinds

    if src.display_name:
        return str(src.display_name)
    if src.kind == "gsheets":
        return "the spreadsheet"
    parts = [p for p in re.split(r"[^a-z]+", str(src.name).lower()) if p]
    kept = [p for p in parts if p not in _FILLER and not p.isdigit()]
    if kept and all(p in _SYSTEMS for p in kept):
        return "the " + " ".join(p.upper() for p in kept)
    if kept:
        return "the " + " ".join(p.upper() if p in _SYSTEMS else p for p in kept) + " database"
    return f"the {kinds.label(src.kind)} database"


def spoken_names(s: Session, company_id: Any) -> dict[str, str]:
    """{key: words} for every source of the company (`spoken`), for a page's finding words."""
    rows = s.scalars(sa.select(Source).where(Source.company_id == company_id)).all()
    return {str(src.name): spoken(src) for src in rows}


def suggest(s: Session, src: Source) -> str:
    from othor.connectors import sap

    # the SAP pack: a recognised SAP database is named for what it is ("SAP Business One")
    product = sap.label(
        s.scalars(
            sa.select(SourceTable.name).where(
                SourceTable.source_id == src.id, SourceTable.gone_at.is_(None)
            )
        )
    )
    if product:
        return product
    rows = s.scalars(
        sa.select(SourceTable)
        .where(
            SourceTable.source_id == src.id,
            SourceTable.use.in_(("metric_source", "dimension")),
        )
        .order_by(
            (SourceTable.use != "metric_source"),  # the tables numbers come from, first
            SourceTable.row_count.desc().nulls_last(),
            SourceTable.name,
        )
    ).all()
    whats: list[str] = []
    for t in rows:
        what = str(t.looks_like or "").split("·", 1)[0].strip() or _noun(t.name)
        if what and what.lower() not in {w.lower() for w in whats}:
            whats.append(what)
        if len(whats) == 2:
            break
    if not whats:
        return src.name
    name = whats[0] if len(whats) == 1 else f"{whats[0]} and {whats[1][:1].lower()}{whats[1][1:]}"
    return name[:MAX]


def _noun(table: str) -> str:
    """What the scan's rules call a table without its label ("fact_invoice" → "Invoice")."""
    from othor.connectors.classify import _STRIP_PREFIX, _words, sentence

    return sentence(_words(_STRIP_PREFIX.sub("", table.lower())))


def clean(text: str) -> str:
    return " ".join(_CTRL.sub(" ", text or "").split())[:MAX]


def rename(s: Session, src: Source, text: str, *, actor: str) -> dict[str, Any]:
    """Save the plain name ("" clears it: the connector's name shows again). One event."""
    new = clean(text) or None
    before = src.display_name
    if new == before:
        return {"changed": False}
    src.display_name = new
    record_event(
        s,
        actor=actor,
        action="source.renamed",
        object_type="source",
        object_id=src.id,
        before={"display_name": before},
        after={"display_name": new},
    )
    return {"changed": True}


# --- #217: words stored with a source's key, shown with its plain name ------------------------


def shown(text: str, names: dict[str, str]) -> str:
    """Stored words that name a source by its key where they place something in it ("37 orders
    in sales_dw have no matching invoice in erp_db"), with the owner's plain name instead (#217).
    Only "in <key>" as a whole word: a run's and a model's sentences quote a finding that way,
    and a key inside another word, or a table's name, is never touched. Nothing stored changes."""
    out = str(text or "")
    for key in sorted(names, key=len, reverse=True):
        name = names[key]
        if not key or not name or key == name:
            continue

        def named(m: re.Match[str], n: str = name) -> str:
            return f"{m.group(1)} {n}"

        out = re.sub(rf"(?<![\w])([Ii]n) {re.escape(key)}(?![\w])", named, out)
    return out


def shown_all(v: Any, names: dict[str, str]) -> Any:
    """`shown` over every string of a stored page body (a Weekly Digest issue, its charts'
    words): the keys a run wrote ("in erp_db") in the page's words for each source (#362)."""
    if not names:
        return v
    if isinstance(v, str):
        return shown(v, names)
    if isinstance(v, list):
        return [shown_all(x, names) for x in v]
    if isinstance(v, tuple):
        return tuple(shown_all(x, names) for x in v)
    if isinstance(v, dict):
        return {k: shown_all(x, names) for k, x in v.items()}
    return v


def reply_label(reply: str, names: dict[str, str]) -> str:
    """A question's reply as the owner reads it ("Sales database is right"); its value stays
    the key, so the answer still finds its side."""
    side = str(reply).removesuffix(" is right")
    if side != reply and names.get(side):
        return f"{names[side]} is right"
    return str(reply)


def prose(p: dict[str, Any] | None, names: dict[str, str]) -> dict[str, Any] | None:
    """An issue's stored prose with Othor AI's sentences naming the sources (`shown`), for the
    page, the email and the PDF; the stored prose is untouched."""
    if not p or p.get("source") != "model" or not names or not isinstance(p.get("model"), dict):
        return p

    def _say(v: Any) -> Any:
        if isinstance(v, str):
            return shown(v, names)
        if isinstance(v, list):
            return [_say(x) for x in v]
        return v

    return {**p, "model": {k: _say(v) for k, v in p["model"].items()}}
