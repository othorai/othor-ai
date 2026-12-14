# SPDX-License-Identifier: Apache-2.0
"""An uploaded Business Model document's text, split into entries by code (U2, steps 1–2).

The text comes from the file by code only: Word paragraphs (headings marked), Markdown or plain
UTF-8 text, a PDF's text layer. An entry starts at an id at the head of a line (`G1 · …`, `#G1`,
`G1.`, `G1 -`, `### N4 · Rebates`) and runs to the next; its lines "Label: value" are its
fields. A section heading (`## 3 · Numbers`) says which section a heading without an id is in.
"""

from __future__ import annotations

import html
import io
import re
from dataclasses import dataclass, field

from othor.bm_document.build import ANSWER, PREFIXES, SECTIONS, WORKED

DOC_ID = re.compile(r"\bBM-[A-HJ-NP-Z2-9]{4}\b")
ENTRY = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*#?([" + PREFIXES + r"])(\d{1,4})"
    r"(?:\s*(?:·|\.|-|–|—|:)\s*|\s*$)(.*?)\s*(?:\*\*)?\s*$"
)
HEADING = re.compile(r"^\s*(#{1,6})\s*(.+?)\s*#*\s*$")
SECTION = re.compile(r"^\s*(?:#{1,6}\s*)?(\d{1,2})\s*(?:·|\.)\s*(.+?)\s*$")
FIELD = re.compile(
    r"^\s*(?:[-*•‣◦]\s*)?(?:\*\*)?([A-Za-z][A-Za-z ’'·]{0,44}?)(?:\*\*)?\s*:\s*(.*)$"
)
FOOTER = re.compile(r"(document BM-[A-Z0-9]{4}.*Page \d+ of \d+|^Page \d+ of \d+$)")
CONTENTS_TAIL = re.compile(
    r"\((?:[A-Z]\d+(?:–[A-Z]\d+)?|none)\)\s*$|\s[A-Z]\d+(–[A-Z]\d+)?$|\snone$"
)
# every label the document writes (and "Name", "Term", "Word" for a heading's own name)
ALL_LABELS = (
    "Text", "Runs", "Over", "Why", "Number", "Target", "By", "Means", "Unit", "Area", "Owner",
    "Latest", "Rule", "Role", "Owns", "When", "Values", "Kind", "Who", "Replies", "Name", "Term",
    "Word", "Where it stands", "Worked out as", "Good when", "Broken down by", "Reads from",
    "At the top of briefs", "Waiting for", "Code map", "Applies to", "Numbers it covers",
    "Tell me when", "Why we ask", ANSWER, "Set by",
)  # fmt: skip
_CANON = {x.casefold(): x for x in ALL_LABELS}
LABELS = set(_CANON)


def _canon(label: str) -> str:
    return _CANON.get(label.casefold(), label)


SECTION_BY_TITLE = {t.casefold().replace("’", "'"): p for _n, t, p in SECTIONS}
SECTION_BY_NUMBER = {n: p for n, _t, p in SECTIONS}


@dataclass
class Written:
    """One entry as the uploaded document has it."""

    ref: str | None  # None: a heading without an id (a new entry, or a document of their own)
    title: str
    prefix: str | None  # its section (from the id, or the section heading above it)
    fields: dict[str, str] = field(default_factory=dict)
    worked: set[str] = field(default_factory=set)  # worked-out labels written
    free: list[str] = field(default_factory=list)  # lines that aren't "Label: value"
    order: int = 0

    def text(self) -> str:
        """The entry as written, for a quote and for the model."""
        head = f"{self.ref} · {self.title}" if self.ref else self.title
        lines = [head] + [f"{k}: {v}" for k, v in self.fields.items()] + self.free
        return "\n".join(lines)


@dataclass
class Split:
    doc_id: str | None
    entries: list[Written]
    sections: set[str]  # section prefixes whose heading is in the document
    text: str  # the whole text, for the quote check
    preamble: list[str] = field(default_factory=list)

    def by_ref(self) -> dict[str, Written]:
        out: dict[str, Written] = {}
        for e in self.entries:
            if e.ref and e.ref not in out:
                out[e.ref] = e
        return out

    def prefixes(self) -> set[str]:
        return self.sections | {e.prefix for e in self.entries if e.ref and e.prefix}


class Unreadable(ValueError):
    pass


def norm(text: str) -> str:
    """Text compared loosely: spaces collapsed, quotes and dashes unified, case kept."""
    t = html.unescape(text)
    t = t.replace("’", "'").replace("“", '"').replace("”", '"').replace("‘", "'")
    t = re.sub(r"\s+([,.;:)])", r"\1", t)
    t = re.sub(r"\(\s+", "(", t)
    return re.sub(r"\s+", " ", t).strip()


def text_of(kind: str, raw: bytes) -> tuple[str, str | None]:
    """(the file's text, the Word file's document id if it carries one). Code only."""
    if kind == "docx":
        from docx import Document

        d = Document(io.BytesIO(raw))
        ident = (d.core_properties.identifier or "").strip() or None
        lines = []
        for p in d.paragraphs:
            t = p.text.strip()
            if not t:
                continue
            style = ((p.style.name if p.style else "") or "").lower()
            m = re.match(r"heading (\d)", style)
            if style == "title":
                t = "# " + t
            elif m:
                t = "#" * min(6, int(m.group(1)) + 1) + " " + t
            lines.append(t)
        for tb in d.tables:
            for r in tb.rows:
                cells = [c.text.strip() for c in r.cells]
                if len(cells) >= 2 and cells[0]:
                    lines.append(f"{cells[0]}: {' '.join(cells[1:])}")
        for sec in d.sections:
            for p in sec.footer.paragraphs:
                if p.text.strip():
                    lines.append(p.text.strip())
        return "\n\n".join(lines), ident
    if kind == "pdf":
        from othor.setup.parse import pdf_text

        text = pdf_text(raw)
        if len(text.strip()) < 40:
            raise Unreadable("scan")
        return text, None
    try:
        return raw.decode("utf-8-sig"), None
    except UnicodeDecodeError as e:
        raise Unreadable("text") from e


def _section_of(line: str) -> str | None:
    m = SECTION.match(line)
    if not m or CONTENTS_TAIL.search(line):
        return None
    if "·" not in line and not line.lstrip().startswith("#"):
        return None
    title = m.group(2).strip().strip("*").casefold().replace("’", "'")
    p = SECTION_BY_TITLE.get(title)
    if p is None and title.startswith("othor ai"):
        p = "S"
    if p is None and title.split(" ")[0].isalpha():
        p = SECTION_BY_NUMBER.get(int(m.group(1))) if line.lstrip().startswith("#") else None
    return p


def split(text: str, ident: str | None = None) -> Split:
    found = DOC_ID.search(ident or "") or DOC_ID.search(text)
    entries: list[Written] = []
    sections: set[str] = set()
    preamble: list[str] = []
    cur: Written | None = None
    last: str | None = None  # the field a wrapped line continues
    section: str | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            last = None
            continue
        if FOOTER.search(line) or line.strip() in ("— Othor AI", "-- Othor AI"):
            continue
        if line.lstrip().startswith("<!--"):
            continue
        p = _section_of(line)
        if p is not None:
            section, cur, last = p, None, None
            sections.add(p)
            continue
        m = ENTRY.match(line)
        if m and (m.group(3) or line.lstrip().startswith("#")):
            cur = Written(
                f"{m.group(1)}{int(m.group(2))}",
                norm(m.group(3).strip("* ")),
                m.group(1),
                order=len(entries),
            )
            entries.append(cur)
            last = None
            continue
        h = HEADING.match(line)
        if h and len(h.group(1)) >= 2 and section is not None:
            title = norm(h.group(2).strip("* "))
            if title.casefold() in ("contents",):
                cur = None
                continue
            cur = Written(None, title, section, order=len(entries))
            entries.append(cur)
            last = None
            continue
        if h and len(h.group(1)) == 1:
            continue  # the title
        f = FIELD.match(line)
        if f and cur is not None:
            label = f.group(1).strip()
            worked = label.casefold().endswith(WORKED.strip().casefold()) or "worked out" in (
                label.casefold()
            )
            label = re.sub(r"\s*·\s*worked out\s*$", "", label, flags=re.I).strip()
            if label.casefold() in LABELS:
                value = f.group(2).strip()
                value = re.sub(r"\s*·\s*worked out\s*$", "", value, flags=re.I)
                key = _canon(label)
                if key == "Set by":
                    last = None
                    continue
                if worked:
                    cur.worked.add(key)
                cur.fields[key] = value
                last = key
                continue
        if cur is None:
            preamble.append(line.strip())
            continue
        if last is not None and not line.lstrip().startswith(("-", "*", "•")):
            # a line broken after a hyphen ("cross-" / "check") joins without a space
            sep = "" if re.search(r"\w-$", cur.fields[last]) else " "
            cur.fields[last] = (cur.fields[last] + sep + line.strip()).strip()
        else:
            cur.free.append(line.strip().lstrip("-*• ").strip())
            last = None
    for e in entries:
        e.fields = {k: norm(v) for k, v in e.fields.items()}
    return Split(found.group(0) if found else None, entries, sections, text, preamble)
