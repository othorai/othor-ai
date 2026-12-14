# SPDX-License-Identifier: Apache-2.0
"""What a question in the side panel is about (0.43.3, owner 1 Dec 2026): this page, another
page, or the whole of last night. Decided by code, never ticked by the person (no "On this page"
checkbox) and never by a model: each question carries the page it was asked from (hidden), and

(a) **this page**: the question names an item the page shows (a finding's title, a figure in it,
    a brief's name, a goal, a section heading) or points at it ("this", "here", "on this page");
(b) **another page**: it names a page or feature that lives elsewhere (Forecasts, Sweep, Look
    back, Discover, Business Model, a brief's name, a goal…): the answer reads that page's stored
    results and links it ("From Forecasts →");
(c) **general**: neither: the whole of last night, the page ignored.

A question that fits none clearly is general (rule 4: no model is ever needed here, and none is
called: rule 8). Only names and computed titles are read, never a row (rule 3)."""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)

HERE, OTHER, GENERAL = "here", "other", "general"

# how a question names a core page itself (beyond its menu label); a plug-in page is named by its
# label (and the label without a final "s": "forecast")
PAGE_WORDS: dict[str, tuple[str, ...]] = {
    "/home": ("home page", "big picture"),
    "/action-plan": ("action plan",),
    "/brief": ("morning brief", "brief", "briefs"),
    "/sweep": ("sweep", "finding", "findings"),
    "/ontology": ("business model", "ontology"),
    "/sources": ("data sources", "data source"),
    "/usage": ("ai usage",),
    "/audit": ("audit log",),
    "/settings": ("settings",),
}
# headings a core page shows (a question naming one is about that page)
SECTIONS: dict[str, tuple[str, ...]] = {
    "/home": ("Suggested", "Questions for you", "This morning"),
    "/ontology": ("To review", "Goals"),
    "/sweep": ("Which checks ran",),
    "/brief": ("Recipients",),
}
# the read tool that answers from a page's stored results, without a model (rule 4)
PAGE_TOOLS: dict[str, str] = {
    "/sweep": "findings",
    "/brief": "brief",
    "/home": "big_picture",
    "/ontology": "business_model_history",
    "/forecasts": "whats_ahead",
}
_DEICTIC = re.compile(
    r"\b(?:on this page|this page|on here|up here|shown here|in here|here|this one|"
    # "this" and "these" alone, never a time ("this month", "these weeks")
    r"th(?:is|ese)(?! (?:month|week|year|quarter|morning|evening|financial|fy|time|season|"
    r"days?|weeks|months|years|quarters)\b))\b",
    re.I,
)
_STOP = frozenset(
    [
        "what",
        "which",
        "when",
        "where",
        "why",
        "does",
        "that",
        "this",
        "with",
        "from",
        "have",
        "your",
        "about",
        "there",
        "their",
        "they",
        "them",
        "into",
        "over",
        "than",
        "then",
        "were",
        "will",
        "would",
        "could",
        "should",
        "more",
        "most",
        "much",
        "many",
        "last",
        "next",
        "week",
        "month",
        "year",
        "today",
        "night",
        "show",
        "tell",
        "give",
        "been",
        "being",
        "also",
        "only",
        "just",
        "some",
        "very",
        "each",
        "other",
    ]
)
_NUM = re.compile(r"[₹$€£]?\d[\d,]*(?:\.\d+)?\s*(?:%|cr\b|l\b|k\b|crore|lakh|days?\b)?", re.I)


@dataclass(frozen=True)
class Page:
    href: str
    label: str
    items: tuple[str, ...] = ()  # what the page shows: titles and names
    words: tuple[str, ...] = ()  # how a question names the page itself
    sections: tuple[str, ...] = ()  # its headings (they place a question on this page only)


@dataclass(frozen=True)
class Scope:
    kind: str  # here · other · general
    page: str = ""  # the page's menu label
    href: str = ""
    item: str = ""  # what the question named, as the page shows it
    tool: str = ""  # the read tool for that page's stored results ("" when none)
    why: str = field(default="", compare=False)  # how it was decided (tests, the event)

    @property
    def note(self) -> str:
        """The line the answer loop reads with the question ("" for general: the page is
        ignored). Names only, never a figure from the page."""
        if self.kind == HERE:
            return f"Asked on {self.page}" + (f", about “{self.item}”" if self.item else "")
        if self.kind == OTHER:
            return f"About {self.page}: answer from what {self.page} stores" + (
                f" (“{self.item}”)" if self.item else ""
            )
        return ""

    def link(self) -> dict[str, str] | None:
        """ "From Forecasts →" under an answer about another page."""
        if self.kind != OTHER or not self.href.startswith("/"):
            return None
        return {"text": f"From {self.page}", "url": self.href}


# --- matching ------------------------------------------------------------------------------------


def _norm(text: str) -> str:
    t = str(text or "").lower().replace("’", "'").replace("‘", "'")
    t = re.sub(r"[“”\"?!,;:()\[\]]", " ", t)
    return " ".join(t.split())


def _tokens(text: str, common: frozenset[str]) -> set[str]:
    return {
        w
        for w in re.findall(r"[a-z][a-z']{3,}", _norm(text))
        if w not in _STOP and w not in common and not w.endswith("'s")
    } | {w[:-2] for w in re.findall(r"[a-z]{3,}'s", _norm(text)) if w[:-2] not in common}


def _numbers(text: str) -> set[str]:
    """A text's figures as one form ("₹1.4 Cr", "1.4 crore" → "1.4cr"; "58 %" → "58%");
    a year or a single digit names nothing."""
    out = set()
    for m in _NUM.finditer(_norm(text)):
        v = re.sub(r"[\s,₹$€£]", "", m.group(0))
        v = v.replace("crore", "cr").replace("lakh", "l").replace("days", "day")
        digits = re.sub(r"\D", "", v)
        if len(digits) < 2 or re.fullmatch(r"20\d\d", v):
            continue
        out.add(v)
    return out


def _names(item: str, common: frozenset[str]) -> set[str]:
    """The item's own names (a word written with a capital: South, Coimbatore, Ravira)."""
    return {
        w.lower().removesuffix("’s").removesuffix("'s")
        for w in re.findall(r"\b[A-Z][a-z][A-Za-z’']+", item)
        if w.lower() not in common and w.lower() not in _STOP
    }


def _without(text: str, common: frozenset[str]) -> str:
    """The text without the business's number names ("receivables over 60 days" names a
    number, not a finding: its 60 is no figure of one)."""
    t = _norm(text)
    for c in sorted((c for c in common if " " in c), key=len, reverse=True):
        t = re.sub(rf"(?<![a-z]){re.escape(c)}(?![a-z])", " ", t)
    return t


def _phrase(q: str, phrase: str) -> bool:
    p = _norm(phrase)
    return bool(p) and re.search(rf"(?<![a-z]){re.escape(p)}(?![a-z])", q) is not None


def item_named(question: str, items: Iterable[str], common: frozenset[str], here: bool) -> str:
    """The item the question names: a short item (a name, a heading) by its whole words; a
    longer one (a finding's title) by its own words. Asked on its page (`here`) one figure,
    one name or two words of it are enough; asked elsewhere, a figure with a word, or three."""
    q = _norm(question)
    bare = _without(question, common)
    qt = _tokens(bare, common)
    qn = _numbers(bare)
    best, score = "", 0
    for it in items:
        it = str(it or "").strip()
        if not it:
            continue
        if len(it.split()) <= 4:
            if not (_phrase(q, it) and _norm(it) not in common):
                continue
            hit = 10 + len(it)
        else:
            words = qt & _tokens(_without(it, common), common)
            nums = len(qn & _numbers(_without(it, common)))
            names = words & _names(it, common)
            near = bool(nums or names or len(words) >= 2)
            far = bool((nums and words) or len(words) >= 3)
            if not (near if here else far):
                continue
            hit = 5 * nums + 2 * len(names) + len(words)
        if hit > score:
            best, score = it, hit
    return best


def page_named(question: str, pages: Iterable[Page]) -> Page | None:
    """The page the question names by its label or one of its words (longest first)."""
    q = _norm(question)
    best: tuple[int, Page] | None = None
    for p in pages:
        for w in p.words:
            w = _norm(w)
            if not w or not _phrase(q, w):
                continue
            if w == "brief" and re.search(r"\bbrief (?:me|us)\b", q):  # "brief me on…"
                continue
            if best is None or len(w) > best[0]:
                best = (len(w), p)
    return best[1] if best else None


def classify(question: str, path: str, pages: Iterable[Page], common: Iterable[str] = ()) -> Scope:
    """This page, another page, or general (the module's rules), by code alone. `common`: words
    that name nothing in particular (the business's number names are on every page)."""
    pages = list(pages)
    common = frozenset(_norm(c) for c in common)
    here = _page_for(path, pages)
    if here is not None:
        hit = item_named(question, (*here.items, *here.sections), common, here=True)
        if hit:
            return _scope(HERE, here, hit, "names what this page shows")
    named = page_named(question, pages)
    if named is not None and (here is None or named.href != here.href):
        hit = item_named(question, named.items, common, here=True)
        return _scope(OTHER, named, hit, f"names {named.label}")
    if here is not None and (named is not None or _DEICTIC.search(question)):
        return _scope(HERE, here, "", "points at this page")
    for p in pages:
        if here is not None and p.href == here.href:
            continue
        hit = item_named(question, p.items, common, here=False)
        if hit:
            return _scope(OTHER, p, hit, f"names what {p.label} shows")
    return Scope(GENERAL, why="names nothing on a page")


def _scope(kind: str, p: Page, item: str, why: str) -> Scope:
    return Scope(kind, p.label, p.href, item, PAGE_TOOLS.get(p.href, ""), why)


def _page_for(path: str, pages: list[Page]) -> Page | None:
    path = str(path or "").split("?", 1)[0]
    best: Page | None = None
    for p in pages:
        h = p.href.rstrip("/") or "/"
        if (path == p.href or path.startswith(h + "/")) and (
            best is None or len(p.href) > len(best.href)
        ):
            best = p
    return best


# --- the pages, from what the night stored -------------------------------------------------------


def menu() -> list[tuple[str, str]]:
    """Every page of the side menu (core and plug-ins) as (address, label)."""
    from othor.core import plugins
    from othor.web.othor_chat_view import PAGES

    out = [(h, label) for h, label in PAGES]
    out += [(n.href.split("?", 1)[0], n.label) for n in plugins.nav_all()]
    return [(h, label) for h, label in out if h.startswith("/") and h not in ("/", "/ask")]


def _words(href: str, label: str) -> tuple[str, ...]:
    """How a question names a page: a core page by its own words (never "summary" alone), a
    plug-in page by its label, and without a final "s" ("forecast" for Forecasts)."""
    if href in PAGE_WORDS:
        return PAGE_WORDS[href]
    low = label.lower()
    return (low, low[:-1]) if low.endswith("s") and len(low) > 4 else (low,)


def pages(s: Any, settings: Any, today: dt.date | None) -> list[Page]:
    """The side menu's pages, each with what it shows (names and computed titles only)."""
    found = {
        "/sweep": _safe(_finding_titles, s, settings, today),
        "/brief": _safe(_brief_names, s),
        "/ontology": _safe(_goal_names, s),
        "/home": _safe(_proposal_texts, s),
    }
    return [
        Page(h, label, found.get(h, ()), _words(h, label), SECTIONS.get(h, ()))
        for h, label in menu()
    ]


def common_words(s: Any) -> list[str]:
    """The business's number and breakdown names: on every page, so they place no question."""
    from othor.ontology import service

    try:
        out = []
        for r in service.active(s, ["metric", "dimension"]):
            out += [str(r.body.get("name") or ""), r.key.replace("_", " ")]
            out += _norm(str(r.body.get("name") or "")).split()
        return [x for x in out if x]
    except Exception:  # a page's index is never worth losing the question over
        log.warning("scope: number names not read", exc_info=True)
        return []


def for_question(s: Any, settings: Any, today: dt.date | None, question: str, path: str) -> Scope:
    if not path:
        return Scope(GENERAL, why="no page")
    return classify(question, path, pages(s, settings, today), common_words(s))


def _safe(fn: Any, *args: Any) -> tuple[str, ...]:
    try:
        return tuple(fn(*args))
    except Exception:
        log.warning("scope: a page's items not read", exc_info=True)
        return ()


def _finding_titles(s: Any, settings: Any, today: dt.date | None) -> list[str]:
    from othor.web import sweep_view as sv

    runs = sv.detecting_runs(s)
    rv = sv.load(s, settings, runs[0], today) if runs and today is not None else None
    if rv is None:
        return []
    new, old = sv.finding_cards(rv)
    return [str(c.get("title") or "") for c in new + old]


def _brief_names(s: Any) -> list[str]:
    import sqlalchemy as sa

    from othor.briefs.models import Brief

    rows = s.scalars(sa.select(Brief).where(Brief.deleted_at.is_(None), Brief.status == "active"))
    out = []
    for b in rows:
        out += [b.name, f"{b.name} brief"]
    return out


def _goal_names(s: Any) -> list[str]:
    from othor.ontology import service

    return [str(r.body.get("name") or "") for r in service.active(s, ["goal"])]


def _proposal_texts(s: Any) -> list[str]:
    import sqlalchemy as sa

    from othor.engine.models import Proposal

    return [p.text for p in s.scalars(sa.select(Proposal).where(Proposal.status == "open"))]
