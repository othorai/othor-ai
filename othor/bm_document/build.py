# SPDX-License-Identifier: Apache-2.0
"""The Business Model document's content: one builder for every format (D1, D2).

`build(s, settings, company, today)` reads the live records, the open suggestions and questions,
the watches and the latest sealed run's stored results, and returns a `Doc`: numbered sections of
entries, each with its fields ("Label: value"), which of them are worked out (computed, ignored
on upload), and whose entry it is (the owner's, Othor AI's assumption, or decided by Othor AI).
Nothing is recomputed and no model is called; no row from a source, no SQL, no secret.

Entry numbers (B1, G1, N4 …) come from `bm_ref`: given the first time an entry is exported and
never reused, so "N4" means the same entry in every export.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
import secrets
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core import fmt
from othor.core.config import Settings
from othor.core.models import Company
from othor.core.numbers import N
from othor.ontology import service
from othor.ontology.models import BmExport, BmRef, OntologyRecord, OntologyVersion

# (number, title, id letter); the order of the document
SECTIONS: tuple[tuple[int, str, str], ...] = (
    (1, "The business", "B"),
    (2, "Goals", "G"),
    (3, "Numbers", "N"),
    (4, "Breakdowns", "D"),
    (5, "Rules and links", "R"),
    (6, "Owners", "O"),
    (7, "Known patterns", "P"),
    (8, "Names and words", "W"),
    (9, "Watches", "T"),
    (10, "Othor AI’s suggestions", "S"),
    (11, "Open questions", "Q"),
)
TITLE_OF = {p: t for _n, t, p in SECTIONS}
NUMBER_OF = {p: n for n, _t, p in SECTIONS}
PREFIXES = "".join(p for _n, _t, p in SECTIONS)
WORDS_TYPES = ("vocabulary", "alias", "customer", "competitor")
DOC_ID_CHARS = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # no 0/O, 1/I/L, U
WORKED = " · worked out"
ANSWER = "Your answer"

UNIT_NAME = {
    "inr": "₹",
    "inr_per_metre": "₹ a metre",
    "count": "a count",
    "metres": "metres",
    "days": "days",
    "hours": "hours",  # #146
    "percent": "%",
    "ratio": "a share",
}
RULE_KIND = {
    "book_of_record": "Which source wins",
    "unit_conversion": "A unit change",
    "currency": "Currency",
    "filter": "Rows left out",
    "join": "A link between tables",
    "reread": "Late changes",
    "threshold": "A limit",
    "reconcile": "A cross-check",
    "pair": "Numbers that move together",
    "allocation": "A split",
}
INTRO = (
    "This is everything Othor AI knows about {name}’s business: the numbers it watches and how "
    "each one is worked out, your goals, who owns what, the rules and patterns it uses, and the "
    "words your team uses. Every brief and every Sweep reads from it.",
    "Each entry has its own number, like G1 or N4, so you can reply about one entry. Entries "
    "marked Othor AI’s assumption are our guesses from your data; please check those first.",
    "To change the Business Model, edit the lines under an entry, delete an entry to remove it, "
    "or write a new one under any heading. Answer a suggestion or a question on its “Your "
    "answer” line. Then upload the document on the Business Model page (⋯ › Update from a "
    "document): Othor AI lists every change it found, and you apply them.",
    "Lines marked worked out are computed from your data every night, so editing them changes "
    "nothing.",
)
SECTION_INTRO = {
    "S": "Ideas from Othor AI that you haven’t answered yet. Write Yes, No, or your own version "
    "on the answer line.",
    "Q": "Write your answer on its line.",
}


@dataclass
class Field:
    label: str
    value: str
    worked: bool = False  # computed from the data: shown, never read back
    blank: bool = False  # an answer line, empty


@dataclass
class Entry:
    ref: str
    title: str
    type: str
    key: str
    fields: list[Field] = field(default_factory=list)
    set_by: tuple[str, str, str] | None = None  # (kind you|ai|decided, lead, note)

    def snapshot(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "key": self.key,
            "title": self.title,
            "fields": {f.label: f.value for f in self.fields if not f.blank},
            "worked": [f.label for f in self.fields if f.worked],
        }


@dataclass
class Section:
    number: int
    title: str
    prefix: str
    entries: list[Entry] = field(default_factory=list)
    intro: str = ""

    @property
    def span(self) -> str:
        if not self.entries:
            return "none"
        return self.entries[0].ref + ("–" + self.entries[-1].ref if len(self.entries) > 1 else "")


@dataclass
class Doc:
    company: str
    title: str
    version: int
    made_on: dt.date
    run_date: dt.date | None
    run_id: Any
    doc_id: str
    currency: str
    sections: list[Section]
    intro: tuple[str, ...]

    @property
    def subtitle(self) -> str:
        parts = [f"Business Model v{self.version}", fmt_long(self.made_on)]
        if self.run_date is not None:
            parts.append(f"from the run of {fmt.day_month_year(self.run_date)}")
        return " · ".join(parts)

    @property
    def footer(self) -> str:
        return (
            f"{self.company} · Business Model v{self.version} · {fmt_long(self.made_on)} · "
            f"document {self.doc_id}"
        )

    def entries(self) -> list[Entry]:
        return [e for sec in self.sections for e in sec.entries]

    def snapshot(self) -> dict[str, Any]:
        return {e.ref: e.snapshot() for e in self.entries()}

    @property
    def counts(self) -> dict[str, int]:
        out = {p: 0 for p in PREFIXES}
        for sec in self.sections:
            out[sec.prefix] = len(sec.entries)
        return out

    def file_name(self, ext: str) -> str:
        return safe_name(f"{self.company} · Business Model v{self.version}.{ext}")


def fmt_long(d: dt.date) -> str:
    return f"{d.day} {calendar.month_name[d.month]} {d.year}"


def safe_name(name: str) -> str:
    """A download's file name: no path, quotes or control characters."""
    out = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", name).strip()
    return re.sub(r"\s+", " ", out)[:150] or "Business Model"


def title_for(company: Company) -> str:
    """The document's title (owner, 27 Nov 2026, open question 7)."""
    return f"How Othor AI understands {company.name}"


# --- stable entry numbers ----------------------------------------------------------------------


def assign(s: Session, wanted: list[tuple[str, str, str]]) -> dict[tuple[str, str], str]:
    """(prefix, type, key) → its stable id; a new one gets the next free number in its section
    (a removed entry's number is never given again)."""
    have = {(r.type, r.key): r.ref for r in s.scalars(sa.select(BmRef))}
    top: dict[str, int] = {}
    for ref in have.values():
        m = re.fullmatch(r"([A-Z])(\d+)", ref)
        if m:
            top[m.group(1)] = max(top.get(m.group(1), 0), int(m.group(2)))
    for prefix, type_, key in wanted:
        if (type_, key) in have:
            continue
        n = top.get(prefix, 0) + 1
        top[prefix] = n
        ref = f"{prefix}{n}"
        s.add(BmRef(type=type_, key=key[:200], ref=ref))
        have[(type_, key)] = ref
    s.flush()
    return have


def doc_id_for(s: Session, version: int, run_id: Any) -> str:
    """One document id per version and run: the same Business Model on the same night gives the
    same document (and the same bytes); a later version or night gets a new one."""
    q = sa.select(BmExport.doc_id).where(BmExport.version == version)
    q = q.where(BmExport.run_id.is_(None) if run_id is None else BmExport.run_id == run_id)
    got = s.scalars(q.limit(1)).first()
    if got:
        return str(got)
    taken = set(s.scalars(sa.select(BmExport.doc_id)))
    while True:
        new = "BM-" + "".join(secrets.choice(DOC_ID_CHARS) for _ in range(4))
        if new not in taken:
            return new


# --- words for each record ---------------------------------------------------------------------


def formula_text(node: Any, names: dict[str, str], refs: dict[str, str], parent: int = 0) -> str:
    """A derived number's formula in names: 'Invoiced value (N2) − Credit notes (N3)'."""
    prec = {"+": 1, "-": 1, "*": 2, "/": 2}
    sym = {"+": " + ", "-": " − ", "*": " × ", "/": " ÷ "}
    if not isinstance(node, dict):
        return str(node)
    if "metric" in node:
        k = str(node["metric"])
        return names.get(k, k) + (f" ({refs[k]})" if k in refs else "")
    if "lit" in node:
        return str(node["lit"])
    if node.get("fn") == "top_share":
        args = node.get("args") or []
        m = formula_text(args[0], names, refs) if args else ""
        n = (args[2] or {}).get("lit") if len(args) > 2 else ""
        by = (args[1] or {}).get("lit") if len(args) > 1 else ""
        return f"the top {n} {by} values’ share of {m}"
    if node.get("fn") == "days_in_period":
        return "days in the period"
    op = node.get("op")
    args = node.get("args") or []
    if op in prec and len(args) == 2:
        p = prec[op]
        left = formula_text(args[0], names, refs, p)
        right = formula_text(args[1], names, refs, p + (1 if op in "-/" else 0))
        out = left + sym[op] + right
        return f"({out})" if p < parent else out
    if "fn" in node:
        return str(node["fn"]).replace("_", " ") + "(…)"
    return "a worked-out formula"


def _expr_words(n: Any) -> str:
    if not isinstance(n, dict):
        return str(n)
    if "col" in n:
        return str(n["col"]).replace("_", " ")
    if "lit" in n:
        return str(n["lit"])
    if "param" in n:
        return "the day"
    op = n.get("op")
    args = [_expr_words(a) for a in n.get("args", [])]
    words = {
        "=": " is ",
        "<>": " is not ",
        "+": " + ",
        "-": " − ",
        "*": " × ",
        "/": " ÷ ",
        "<": " below ",
        ">": " above ",
        "<=": " at most ",
        ">=": " at least ",
        "and": " and ",
        "or": " or ",
    }
    if op in words and len(args) == 2:
        return args[0] + words[op] + args[1]
    if op == "in":
        return f"{args[0]} is one of {', '.join(args[1:])}"
    if op == "not_null":
        return f"{args[0]} is filled in"
    if op == "is_null":
        return f"{args[0]} is empty"
    if "fn" in n:
        return str(n["fn"]).replace("_", " ")
    return "a condition"


def base_text(b: dict[str, Any]) -> str:
    """A part read from one table, in words: 'Sum of net amount from invoices where status is
    not X'. Names only (table and column names the Business Model holds), never values read."""
    m = b.get("measure") or {}
    t = (b.get("table") or {}).get("table", "")
    what = {
        "sum": "Sum of",
        "count": "Count of rows in",
        "count_distinct": "Count of different",
        "avg": "Average of",
        "stddev": "Spread of",
        "min": "Smallest",
        "max": "Largest",
        "last": "Latest",
    }.get(str(m.get("agg", "")), str(m.get("agg", "")))
    col = _expr_words(m.get("expr")) if m.get("expr") else ""
    out = f"{what} {col} from {t}" if col else f"{what} {t}"
    filters = [_expr_words(f) for f in b.get("filters") or []]
    return re.sub(r"\s+", " ", out + (" where " + "; ".join(filters) if filters else "")).strip()


def tables_of(
    key: str, bodies: dict[str, dict[str, Any]], seen: set[str] | None = None
) -> list[tuple[str, str]]:
    """(source, table) pairs a number reads, through its parts."""
    seen = seen if seen is not None else set()
    if key in seen or key not in bodies:
        return []
    seen.add(key)
    b = bodies[key]
    if b.get("table"):
        return [(str(b["table"].get("source", "")), str(b["table"].get("table", "")))]
    from othor.ontology.types import walk

    out: list[tuple[str, str]] = []
    for n in walk(b.get("formula")) if b.get("formula") else []:
        if "metric" in n:
            for x in tables_of(str(n["metric"]), bodies, seen):
                if x not in out:
                    out.append(x)
    return out


def reads_from(pairs: list[tuple[str, str]]) -> str:
    by: dict[str, list[str]] = {}
    for src, t in pairs:
        by.setdefault(src, [])
        if t not in by[src]:
            by[src].append(t)
    return "; ".join(f"{src} › {', '.join(ts)}" for src, ts in by.items()) or "—"


def unit_text(b: dict[str, Any]) -> str:
    unit = UNIT_NAME.get(str(b.get("unit") or "inr"), str(b.get("unit")))
    return f"{unit}, by {b.get('grain') or 'month'}"


def good_text(b: dict[str, Any]) -> str:
    from othor.ontology import good_direction as gd

    way = b.get("good_when")
    if way == "range":
        lo, hi = gd.range_text(b, b["good_low"], b["good_high"]).split("–", 1)
        # both ends in the range's own unit, as the range writes the high end: "2.2× and 3.6×"
        # (#174: a multiple, never "2.2%"), "18 hours and 26 hours", "35% and 45%"
        for tail in ("×", "%", " days", " hours"):
            if hi.endswith(tail):
                if not lo.endswith(tail):
                    lo = lo + tail
                break
        return f"between {lo} and {hi}"
    return {"up": "up", "down": "down", "watch": "just watch it"}.get(str(way), "not set")


def target_text(b: dict[str, Any], unit: str | None) -> str:
    from othor.briefs import values

    word = "at most" if b.get("direction") == "at_most" else "at least"
    t = b["target"]
    shown = values.goal_target(unit, t) if unit in ("days", "count") else values.text(unit, t)
    if unit == "days":
        shown = shown.removesuffix(" d") + " days"
    tail = " for the financial year" if b.get("aggregate") == "fiscal_year_total" else ""
    return f"{word} {shown}{tail}"


def window_text(w: dict[str, Any]) -> str:
    kind = w.get("kind")
    if kind == "annual":
        a = _md(str(w.get("start")))
        b = _md(str(w.get("end")))
        return f"{a} to {b}, every year"
    if kind == "range":
        d1 = dt.date.fromisoformat(str(w["start"]))
        d2 = dt.date.fromisoformat(str(w["end"]))
        return f"{fmt.day_month_year(d1)} to {fmt.day_month_year(d2)}"
    if kind == "quarter_end_days":
        return f"the last {w.get('days')} days of each quarter"
    if kind == "week_of":
        days = [dt.date.fromisoformat(str(x)) for x in w.get("dates") or []]
        return "the week of " + ", ".join(fmt.day_month_year(d) for d in days)
    return "—"


def _md(mmdd: str) -> str:
    m, d = (int(x) for x in mmdd.split("-"))
    return f"{d} {calendar.month_abbr[m]}"


# --- whose entry it is (rule 12) ---------------------------------------------------------------


STAFF_NOTE = {
    "from your document": "from a document",
    "your answer on Home": "an answer on Home",
}


def set_by(
    r: OntologyRecord,
    decided: dict[Any, str],
    setup_day: dt.date | None,
    staff: frozenset[str] = frozenset(),
) -> tuple[str, str, str]:
    """(kind, lead, note): the owner's own, Othor AI's assumption applied by the owner, or
    decided by Othor AI and not checked yet; from the record's citation and the decided tag. One
    of Othor AI's own people set it up for the customer (`staff`, owner 27 Nov 2026): "Set up for
    you by Othor AI", never "Yours"."""
    kind, lead, note = _set_by(r, decided, setup_day)
    if r.created_by not in staff or kind == "decided":
        return kind, lead, note
    from othor.core.staff import LEAD

    if kind == "ai":
        return kind, lead, note.replace("applied by you", "applied for you by Othor AI")
    for a, b_ in STAFF_NOTE.items():
        note = note.replace(a, b_)
    return kind, LEAD, note.replace("changed by you", "changed")


def _set_by(
    r: OntologyRecord, decided: dict[Any, str], setup_day: dt.date | None
) -> tuple[str, str, str]:
    ref = r.source_ref or {}
    when = r.created_at.date() if r.created_at else None
    if r.id in decided:
        return ("decided", "Decided by Othor AI", f"on {decided[r.id]}, not checked yet")
    if "proposal" in ref or r.created_by == "othor_ai":
        return (
            "ai",
            "Othor AI’s assumption",
            "applied by you" + (f" on {fmt.day_month(when)}" if when else ""),
        )
    if ref.get("upload"):
        loc = f", {ref['locator']}" if ref.get("locator") else ""
        return ("you", "Yours", f"from {ref['upload']}{loc}")
    if ref.get("document"):
        return ("you", "Yours", "from your document" + (f", {fmt.day_month(when)}" if when else ""))
    if "answer" in ref:
        return ("you", "Yours", "your answer on Home")
    if "chat" in ref:
        return ("you", "Yours", "in the chat" + (f", {fmt.day_month(when)}" if when else ""))
    if (r.version_from or 1) <= 1:
        return (
            "you",
            "Yours",
            "at setup" + (f", {fmt.day_month_year(setup_day)}" if setup_day else ""),
        )
    return ("you", "Yours", "changed by you" + (f" on {fmt.day_month(when)}" if when else ""))


# --- the builder -------------------------------------------------------------------------------


def build(
    s: Session,
    settings: Settings,
    company: Company,
    today: dt.date,
    *,
    doc_id: str | None = None,
) -> Doc:
    """The whole document (call inside the company's tenant scope). Assigns stable ids to new
    entries; writes nothing else."""
    from othor.web import ontology_view as ov

    rd = ov.run_data(s, settings)
    versions = service.history(s)
    version = versions[0].number if versions else 0
    v1 = next((v for v in versions if v.number == 1), None)
    setup_day = v1.created_at.date() if v1 is not None and v1.created_at else None
    live = service.active(s)
    by_type: dict[str, list[OntologyRecord]] = {}
    for r in live:
        by_type.setdefault(r.type, []).append(r)
    metrics = [
        r
        for r in by_type.get("metric", [])
        if (r.body or {}).get("status") not in ("suggested", "declined")
    ]
    order = {k: i for i, k in enumerate(rd.spec.get("order", []))}
    metrics.sort(key=lambda r: (0 if r.body.get("headline") else 1, order.get(r.key, 999), r.key))
    from othor.home import answers

    decided = {
        r.id: fmt.day_month(on) for r in answers.decided_records(s) if (on := _decided_on(r))
    }
    facts = [r for r in by_type.get("business_fact", []) if not r.key.startswith("setting:")]
    goals = sorted(by_type.get("goal", []), key=lambda r: (str(r.body.get("by")), r.key))
    breakdowns = by_type.get("breakdown", [])
    rules = [r for r in by_type.get("rule", [])]
    owners = by_type.get("owner", [])
    patterns = by_type.get("known_pattern", [])
    used_maps = {str(b.body.get("vocabulary")) for b in breakdowns if b.body.get("vocabulary")}
    words = [
        r
        for t in WORDS_TYPES
        for r in by_type.get(t, [])
        if not (r.type == "vocabulary" and r.key in used_maps)
    ]
    from othor.engine.models import Watch

    watches = list(
        s.scalars(
            sa.select(Watch).where(Watch.stopped_at.is_(None)).order_by(Watch.created_at, Watch.id)
        )
    )
    props = suggestions(s)
    questions = answers.queue(s, today) + answers.set_aside(s, today)

    wanted: list[tuple[str, str, str]] = [("B", "business_fact", r.key) for r in facts]
    wanted += [("B", "setting", "fiscal_year"), ("B", "materiality", "company")]
    wanted += [("G", "goal", r.key) for r in goals]
    wanted += [("N", "metric", r.key) for r in metrics]
    wanted += [("D", "breakdown", r.key) for r in breakdowns]
    wanted += [("R", "rule", r.key) for r in rules]
    wanted += [("O", "owner", r.key) for r in owners]
    wanted += [("P", "known_pattern", r.key) for r in patterns]
    wanted += [("W", r.type, r.key) for r in words]
    wanted += [("T", "watch", str(w.id)) for w in watches]
    wanted += [("S", "proposal", str(p.id)) for p in props]
    wanted += [("Q", "question", str(q.id)) for q in questions]
    refs = assign(s, wanted)
    nref = {k: refs[("metric", k)] for (_p, t, k) in wanted if t == "metric"}
    oref = {k: refs[("owner", k)] for (_p, t, k) in wanted if t == "owner"}
    names = {r.key: str(r.body.get("name") or r.key) for r in metrics}
    bodies = {r.key: dict(r.body) for r in metrics}
    bd_names = {r.key: str(r.body.get("name") or r.key) for r in breakdowns}

    from othor.core import staff as staff_

    staff = staff_.actors(s, settings, company)

    def by(r: OntologyRecord) -> tuple[str, str, str]:
        return set_by(r, decided, setup_day, staff)

    def named(k: str) -> str:
        return names.get(k, k) + (f" ({nref[k]})" if k in nref else "")

    sec: dict[str, list[Entry]] = {p: [] for p in PREFIXES}

    # 1 · the business
    for r in facts:
        title = (
            "What the company does" if r.body.get("kind") == "description" else "About the business"
        )
        sec["B"].append(
            Entry(
                refs[("business_fact", r.key)],
                title,
                "business_fact",
                r.key,
                [Field("Text", str(r.body.get("text", "")))],
                by(r),
            )
        )
    start = int(company.fiscal_year_start_month or 4)
    end = (start - 2) % 12 + 1
    sec["B"].append(
        Entry(
            refs[("setting", "fiscal_year")],
            "Financial year",
            "setting",
            "fiscal_year",
            [Field("Runs", f"{calendar.month_name[start]} to {calendar.month_name[end]}")],
            ("you", "Yours", "in Settings"),
        )
    )
    floor = ov.floor_line(s, settings, company)
    mat = next(iter(by_type.get("materiality", [])), None)
    fl = [Field("Over", f"{floor['value']} at stake")]
    # Why explains the amount used; 1% of a month's revenue is offered, never read as the reason
    # for a different amount (fixes 0.42.1)
    also = (
        f" 1% of a typical month’s revenue would be {N.money(floor['suggest'])}."
        if floor.get("suggest")
        else ""
    )
    if not floor.get("owner"):
        fl.append(Field("Why", "The amount every company starts with." + also, worked=True))
    elif also:
        fl.append(Field("Why", "The amount you set." + also, worked=True))
    sec["B"].append(
        Entry(
            refs[("materiality", "company")],
            "Problems worth reporting",
            "materiality",
            "company",
            fl,
            by(mat) if mat is not None else ("you", "The default", "until you set your own"),
        )
    )

    # 2 · goals
    track = {g["key"]: g["track"] for g in ov.goal_rows(s, rd, today)} if goals else {}
    for r in goals:
        b = r.body
        unit = (rd.spec.get("metrics", {}).get(str(b.get("metric"))) or {}).get("unit") or (
            bodies.get(str(b.get("metric")), {}).get("unit")
        )
        f = [
            Field("Number", named(str(b.get("metric")))),
            Field("Target", target_text(b, unit)),
            Field("By", fmt.day_month_year(dt.date.fromisoformat(str(b["by"])))),
        ]
        if track.get(r.key):
            f.append(Field("Where it stands", track[r.key], worked=True))
        sec["G"].append(
            Entry(refs[("goal", r.key)], str(b.get("name") or r.key), "goal", r.key, f, by(r))
        )

    # 3 · numbers
    owner_of: dict[str, str] = {}
    for o in owners:
        for a in o.body.get("areas") or []:
            owner_of.setdefault(str(a), o.key)
    owner_name = {o.key: str(o.body.get("name") or o.key) for o in owners}
    from othor.ontology import areas

    for r in metrics:
        b = r.body
        f = [Field("Means", str(b.get("description") or ""))]
        if b.get("formula"):
            f.append(Field("Worked out as", formula_text(b["formula"], names, nref)))
        elif b.get("table"):
            f.append(Field("Worked out as", base_text(b)))
        f.append(Field("Unit", unit_text(b)))
        f.append(Field("Good when", good_text(b)))
        f.append(
            Field(
                "Broken down by",
                ", ".join(bd_names.get(x, x) for x in b.get("breakdowns") or []) or "—",
            )
        )
        f.append(Field("Reads from", reads_from(tables_of(r.key, bodies))))
        f.append(Field("Area", areas.label(b.get("area"))))
        f.append(Field("At the top of briefs", "yes" if b.get("headline") else "no"))
        who = owner_of.get(r.key)
        f.append(Field("Owner", f"{owner_name[who]} ({oref[who]})" if who else "no one yet"))
        if b.get("status") == "needs_source":
            f.append(Field("Waiting for", str(b.get("needs") or "a source"), worked=True))
        else:
            t = ov.tile_for(rd, r.key)
            if t is not None:
                f.append(Field("Latest", latest_text(t), worked=True))
        sec["N"].append(Entry(refs[("metric", r.key)], names[r.key], "metric", r.key, f, by(r)))

    # 4 · breakdowns
    vocab = {r.key: r for r in by_type.get("vocabulary", [])}
    for r in breakdowns:
        b = r.body
        where = " › ".join(x for x in (b.get("table") or "", b.get("column") or "") if x)
        f = [Field("Reads from", where or "a worked-out value")]
        vm = vocab.get(str(b.get("vocabulary") or ""))
        if vm is not None and vm.body.get("kind") == "prefix_map":
            f.append(Field("Code map", code_map_text(vm.body)))
        sec["D"].append(
            Entry(refs[("breakdown", r.key)], bd_names[r.key], "breakdown", r.key, f, by(r))
        )

    # 5 · rules and links
    for r in rules:
        b = r.body
        f = [Field("Rule", str(b.get("text") or RULE_KIND.get(str(b.get("kind")), "")))]
        f.append(Field("Applies to", applies_to(b, names)))
        sec["R"].append(
            Entry(
                refs[("rule", r.key)],
                RULE_KIND.get(str(b.get("kind")), "A rule"),
                "rule",
                r.key,
                f,
                by(r),
            )
        )

    # 6 · owners: each owned thing by its plain name (fixes 0.42.1); a rule by its kind and its
    # entry number, so two cross-checks stay apart and the line reads back
    rule_names = {
        r.key: f"{RULE_KIND.get(str(r.body.get('kind')), 'A rule')} ({refs[('rule', r.key)]})"
        for r in rules
    }
    pattern_names = {r.key: str(r.body.get("name") or r.key) for r in patterns}
    for r in owners:
        b = r.body
        owns = (
            ", ".join(
                areas.owned_name(str(a), names, bd_names, rule_names, pattern_names)
                for a in b.get("areas") or []
            )
            or "—"
        )
        f = [Field("Role", str(b.get("role") or "—")), Field("Owns", owns)]
        sec["O"].append(Entry(refs[("owner", r.key)], owner_name[r.key], "owner", r.key, f, by(r)))

    # 7 · known patterns
    for r in patterns:
        b = r.body
        nums = (
            ", ".join(names.get(str(k), str(k)) for k in b.get("metrics") or []) or "every number"
        )
        f = [
            Field("When", window_text(dict(b.get("window") or {}))),
            Field("Numbers it covers", nums),
        ]
        sec["P"].append(
            Entry(
                refs[("known_pattern", r.key)],
                str(b.get("name") or r.key),
                "known_pattern",
                r.key,
                f,
                by(r),
            )
        )

    # 8 · names and words
    for r in words:
        b = r.body
        if r.type == "vocabulary" and b.get("kind") == "values":
            f = [Field("Values", ", ".join(str(v) for v in b.get("values") or []))]
        elif r.type == "vocabulary" and b.get("kind") == "prefix_map":
            f = [Field("Code map", code_map_text(b))]
        elif r.type == "vocabulary":
            f = [Field("Means", str(b.get("text") or ""))]
        elif r.type == "alias":
            f = [Field("Means", str(b.get("means") or ""))]
        else:
            f = [Field("Kind", "a key customer" if r.type == "customer" else "a competitor")]
        title = str(b.get("term") or b.get("name") or r.key)
        sec["W"].append(Entry(refs[(r.type, r.key)], title, r.type, r.key, f, by(r)))

    # 9 · watches
    from othor.engine.watches import label as watch_label

    for w in watches:
        ind = w.indicator or {}
        m = str(ind.get("metric") or "")
        unit = bodies.get(m, {}).get("unit")
        limit = watch_label(w, unit).split(" · ")[0].removeprefix("alert ")
        verb = "goes above" if w.direction == "above" else "falls below"
        limit = limit.removeprefix("above ").removeprefix("below ")
        f = [
            Field("Number", named(m) if m else "—"),
            Field("Tell me when", f"it {verb} {limit}"),
            Field("Who", w.owner_name or "—"),
        ]
        sec["T"].append(
            Entry(
                refs[("watch", str(w.id))],
                w.label,
                "watch",
                str(w.id),
                f,
                ("you", "Yours", f"since {fmt.day_month(w.since)}"),
            )
        )

    # 10 · suggestions; 11 · questions
    from othor.web.home_view import proposal_row

    for p in props:
        row = proposal_row(p)
        why = str(row.get("line") or row.get("from") or "")
        f = [Field("Why", why)] if why else []
        f.append(Field(ANSWER, "", blank=True))
        sec["S"].append(Entry(refs[("proposal", str(p.id))], p.text, "proposal", str(p.id), f))
    for q in questions:
        f = [Field("Why we ask", q.why)] if q.why else []
        if q.quick_replies:
            f.append(Field("Replies", " · ".join(q.quick_replies)))
        f.append(Field(ANSWER, "", blank=True))
        sec["Q"].append(Entry(refs[("question", str(q.id))], q.text, "question", str(q.id), f))

    sections = [Section(n, t, p, sec[p], SECTION_INTRO.get(p, "")) for n, t, p in SECTIONS]
    return Doc(
        company=company.name,
        title=title_for(company),
        version=version,
        made_on=today,
        run_date=rd.run.run_date if rd.run is not None else None,
        run_id=rd.run.id if rd.run is not None else None,
        doc_id=doc_id or doc_id_for(s, version, rd.run.id if rd.run is not None else None),
        currency=company.currency or "INR",
        sections=sections,
        intro=tuple(p.format(name=company.name) for p in INTRO),
    )


def _decided_on(r: OntologyRecord) -> dt.date | None:
    ref = r.source_ref or {}
    try:
        return dt.date.fromisoformat(str(ref.get("decided_on")))
    except ValueError:
        return r.created_at.date() if r.created_at else None


def latest_text(t: dict[str, Any]) -> str:
    """The tile's stored value and its period, as the brief shows it."""
    try:
        period = dt.date.fromisoformat(str(t.get("period")))
    except ValueError:
        return str(t["value"])
    g = t.get("grain")
    when = (
        f"{calendar.month_name[period.month]} {period.year}"
        if g == "month"
        else (f"the week of {fmt.day_month(period)}" if g == "week" else fmt.day_month_year(period))
    )
    return f"{t['value']} in {when}" + (f" · {t['stale']}" if t.get("stale") else "")


def code_map_text(b: dict[str, Any]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted((b.get("entries") or {}).items()))


def applies_to(b: dict[str, Any], names: dict[str, str]) -> str:
    if b.get("over") and b.get("kind") in ("pair", "reconcile"):
        return " and ".join(names.get(str(k), str(k)) for k in b["over"])
    if b.get("metric"):
        return names.get(str(b["metric"]), str(b["metric"]))
    t = b.get("table") or {}
    if t:
        return f"{t.get('source', '')} › {t.get('table', '')}"
    if b.get("concept"):
        return str(b["concept"])
    return "—"


def suggestions(s: Session) -> list[Any]:
    """Othor AI's open suggestions: the core's kinds, and a plug-in's (External Signals) while
    that plug-in is on (its kind is registered only then); never a join's tabs."""
    from othor.engine.models import Proposal
    from othor.engine.proposals import PROPOSALS
    from othor.web.home_view import KIND_LABEL

    rows = s.scalars(
        sa.select(Proposal)
        .where(Proposal.status == "open", Proposal.kind != "join")
        .order_by(Proposal.created_at, Proposal.id)
    ).all()
    return [p for p in rows if p.kind in KIND_LABEL or p.kind in PROPOSALS]


def counts(s: Session, today: dt.date) -> dict[str, int]:
    """How many entries, suggestions and questions a document made now would hold (the panel's
    "No document yet?" line), counted without building it."""
    from othor.engine.models import Watch
    from othor.home import answers

    live = service.active(s)
    types = {"goal", "metric", "breakdown", "rule", "owner", "known_pattern", *WORDS_TYPES}
    maps = {str(r.body.get("vocabulary")) for r in live if r.type == "breakdown"}
    n = sum(
        1
        for r in live
        if r.type in types
        and not (r.type == "metric" and (r.body or {}).get("status") in ("suggested", "declined"))
        and not (r.type == "vocabulary" and r.key in maps)
    )
    n += sum(1 for r in live if r.type == "business_fact" and not r.key.startswith("setting:"))
    n += 2  # the financial year and the floor
    n += int(
        s.scalar(sa.select(sa.func.count()).select_from(Watch).where(Watch.stopped_at.is_(None)))
        or 0
    )
    sug = len(suggestions(s))
    qs = len(answers.queue(s, today)) + len(answers.set_aside(s, today))
    return {
        "entries": n + sug + qs,
        "suggestions": sug,
        "questions": qs,
        "version": service.current_number(s),
    }


def version_row(s: Session, n: int) -> OntologyVersion | None:
    return s.scalars(sa.select(OntologyVersion).where(OntologyVersion.number == n)).first()


def money_amount(text: str) -> Decimal:
    """The floor as written ('₹5 L at stake')."""
    from othor.web.ontology_view import parse_floor

    return parse_floor(re.sub(r"\s+at stake\s*$", "", text.strip(), flags=re.I))
