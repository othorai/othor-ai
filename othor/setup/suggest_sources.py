# SPDX-License-Identifier: Apache-2.0
"""Suggested sources (10a, 6c "Suggested", 6e): from where the owner said the data lives, their
business message and their uploads (SQL schema names, sheet and file names). Rules only."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from othor.setup.parse import Ref

KINDS = {
    "mysql": "MySQL",
    "postgres": "PostgreSQL",
    "gsheets": "Google Sheets",
    "sqlserver": "SQL Server",
    "oracle": "Oracle",
    "snowflake": "Snowflake",
    "bigquery": "BigQuery",
    "redshift": "Redshift",
    "clickhouse": "ClickHouse",
}
# C1 (1 Dec 2026): a database named by its product, before the guesses from words like "dw"
_NAMED = (
    (r"sql ?server|mssql|azure sql", "sqlserver"),
    (r"\boracle\b", "oracle"),
    (r"snowflake", "snowflake"),
    (r"big ?query", "bigquery"),
    (r"redshift", "redshift"),
    (r"click ?house", "clickhouse"),
)


# SAP (the SAP pack, 12 Dec 2026): Business One runs on SQL Server or SAP HANA, and on SQL
# Server the SQL Server connector reads it. S/4HANA and HANA alone aren't offered yet: reading
# HANA is the plan's Step B.
SAP_B1 = "SAP Business One"
SAP_B1_NOTE = "Business One's SQL Server database, read where it is"
_SAP_B1 = re.compile(r"\bsap(?: business one| b1)?\b|\bbusiness one\b", re.I)
_SAP_HANA_ONLY = re.compile(r"\bs/?4|\bs4hana\b|\bhana\b|\becc\b", re.I)


@dataclass
class Suggestion:
    term: str  # what the owner (or a file) called it
    kind: str  # mysql postgres gsheets
    name: str | None  # erp_db, MIS-Weekly
    files: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    # the SAP pack: a product the owner named ("SAP Business One"), read through a database
    # connector; the name is the product's, not the database's, so the form doesn't take it
    note: str = ""
    product: bool = False

    @property
    def title(self) -> str:
        k = KINDS[self.kind]
        return f"{k} · {self.name}" if self.name and self.kind != "postgres" else k

    @property
    def text(self) -> str:
        parts = []
        if self.tables:
            parts.append(", ".join(t.replace("_", " ") for t in self.tables[:5]).capitalize() + ".")
        if self.note and not self.tables:
            parts.append(self.note + ".")
        if self.files:
            parts.append("Found in " + " and ".join(self.files[:2]) + ".")
        return (
            " ".join(parts)
            or "Not connected yet. Connect it and its tables are scanned before use."
        )

    @property
    def href(self) -> str:
        return f"/setup/sources/{self.kind}/new"


def _kind(text: str) -> str | None:
    t = text.lower()
    for pattern, kind in _NAMED:
        if re.search(pattern, t):
            return kind
    if re.search(r"postgres|warehouse|_dw\b|\bdw\b", t):
        return "postgres"
    if re.search(r"mysql|_db\b|\berp\b|accounts", t):
        return "mysql"
    if re.search(r"sheet|mis\b|tracker|excel", t):
        return "gsheets"
    return None


def suggest(
    data_lives: list[str], message: str, refs: list[tuple[str, Ref]], connected: set[str]
) -> list[Suggestion]:
    out: dict[str, Suggestion] = {}

    def add(
        term: str,
        kind: str | None,
        name: str | None,
        file: str | None = None,
        table: str | None = None,
    ) -> None:
        if kind is None:
            return
        key = (name or term).lower()
        if key in {c.lower() for c in connected}:
            return
        sug = out.setdefault(key, Suggestion(term, kind, name))
        if file and file not in sug.files:
            sug.files.append(file)
        if table and table not in sug.tables:
            sug.tables.append(table)

    for text in [*data_lives, message]:  # the SAP pack: SAP named anywhere the owner wrote
        if (m := _SAP_B1.search(text)) is not None and not _SAP_HANA_ONLY.search(text):
            key = "sap business one"
            if key not in {c.lower() for c in connected} and key not in out:
                out[key] = Suggestion(
                    m.group(0), "sqlserver", SAP_B1, note=SAP_B1_NOTE, product=True
                )
    for term in data_lives:
        if _SAP_B1.search(term):
            continue
        t = term.strip()
        # the owner's own capitals stay ("MIS-Weekly"); only a lower-case first letter is raised
        name = term if re.fullmatch(r"[a-z0-9_]+", term) else t[:1].upper() + t[1:]
        add(term, _kind(term), name)
    for m in re.finditer(r"\b([a-z]+_(?:db|dw))\b", message):
        add(m.group(1), _kind(m.group(1)), m.group(1))
    if re.search(r"order tracker", message, re.I):
        add("order tracker", "gsheets", "Order tracker")
    for file, r in refs:
        if r.kind == "table" and r.data.get("schema"):
            schema = str(r.data["schema"])
            add(schema, _kind(schema), schema, file, str(r.data.get("table") or ""))
        for m in re.finditer(r"\b([a-z]+_(?:db|dw))\b", r.text):
            add(m.group(1), _kind(m.group(1)), m.group(1), file)
    return list(out.values())[:4]


# the words that only name a kind of source, not a particular one
_KIND_WORDS = {
    "postgres": {"postgresql", "postgres", "pg"},
    "mysql": {"mysql"},
    "gsheets": {"google", "sheets", "sheet", "gsheets"},
    "sqlserver": {"sql", "server", "sqlserver", "mssql", "azure", "sap", "business", "one"},
    "oracle": {"oracle"},
    "snowflake": {"snowflake"},
    "bigquery": {"bigquery", "big", "query"},
    "redshift": {"redshift", "amazon", "aws"},
    "clickhouse": {"clickhouse", "click", "house"},
}


def without_connected_kinds(sugs: list[Suggestion], kinds: set[str]) -> list[Suggestion]:
    """Drop a suggestion that only names a kind ("PostgreSQL") once a source of that kind is
    connected (#19); a named one ("erp_db") stays until it is connected under that name."""

    def bare(x: Suggestion) -> bool:
        words = {w for w in re.split(r"[^a-z0-9]+", (x.name or x.term).lower()) if w}
        return bool(words) and words <= _KIND_WORDS.get(x.kind, set())

    return [x for x in sugs if not (x.kind in kinds and bare(x))]
