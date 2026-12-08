# SPDX-License-Identifier: Apache-2.0
"""One night facts record (0.51): a finding's tag, its age, the night's tag counts and which item
leads are worked out once, in `othor/night_facts.py` (and the brief step that makes the record
with it), and every page, email and tool reads them there. This guard fails when a page-side
module works one out again by the patterns pages used before 0.51:

- age: a finding's `first_seen` or `days_open` read by a page (the record's `first_night` and
  `nights_open`, or a finding a page already holds with them applied: `night_facts.shown`).
- tag: a tag told from its stored words (`"Came back"`, `"Worse"` compared, "day N" parsed back out
  of "Open · day N") instead of `night_facts.tag_of` / `tag_counts` / `word`.
- still open: "Still open, day N" written by a page (only the brief's headline writes it).
- lead: the lead chosen outside the one rule (`lead_headline`, `choose_lead` called by a page).

The engine and the brief step are where the facts come from and are not scanned. The allow-list
names each exception and why. Tests are not scanned.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGE_SIDE = ("othor/web/", "othor/tools/", "othor/mail/", "othor/chat/", "othor/home/", "othor_ee/")

RULES: dict[str, re.Pattern[str]] = {
    "age": re.compile(r"[\"']first_seen[\"']|[\"']days_open[\"']"),
    "tag": re.compile(
        r"(==|startswith\()\s*\(?[\"'](Came back|Worse|Better)[\"']|"
        r"in \([\"'](Worse|Better|New)[\"'], [\"']|day \(\\d\+\)"
    ),
    "still open": re.compile(r"Still open, day"),
    "lead": re.compile(r"\blead_headline\(|\bchoose_lead\("),
}

# (rule, path): why it may
ALLOWED: dict[tuple[str, str], str] = {
    ("age", "othor/web/smaller_view.py"): (
        "a made-up finding for a smaller view's own panel (first seen today, no age shown)"
    ),
    ("age", "othor_ee/look_back/suggest.py"): (
        "reads the findings its job passes, with the record's facts applied (night_facts.shown)"
    ),
    ("age", "othor_ee/plain_facts/service.py"): (
        "the Digest's first night: the record's first_night, else the stored row's (a finding "
        "the latest night's record no longer names)"
    ),
    ("tag", "othor/mail/messages.py"): (
        "an issue made before rules 13 (no stored lead): its subject's day read from its own "
        "stored item tag, as it was sent"
    ),
    ("tag", "othor/web/sweep_view.py"): (
        "the tag's tone on a finding that already carries the record's tag (sweep_view.load)"
    ),
}


def _files() -> list[Path]:
    out: list[Path] = []
    for top in ("othor", "othor_ee"):
        for f in (ROOT / top).rglob("*.py"):
            rel = f.relative_to(ROOT).as_posix()
            if "/tests/" in rel or "/migrations/" in rel or not rel.startswith(PAGE_SIDE):
                continue
            out.append(f)
    return out


def test_facts_are_worked_out_once() -> None:
    bad = []
    for f in _files():
        rel = f.relative_to(ROOT).as_posix()
        for rule, pat in RULES.items():
            if (rule, rel) in ALLOWED:
                continue
            for n, line in enumerate(f.read_text().splitlines(), 1):
                if pat.search(line) and not line.lstrip().startswith("#"):
                    bad.append(f"{rel}:{n}: {rule}: {line.strip()}")
    assert bad == [], "read it from othor.night_facts (one night facts record, 0.51):\n" + (
        "\n".join(bad)
    )


def test_templates_work_out_no_age() -> None:
    """A template shows the days a view passed it, never a finding's first seen or days open."""
    bad = []
    for f in (ROOT / "othor").rglob("*.html"):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if "first_seen" in line or "days_open" in line or "Still open, day" in line:
                bad.append(f"{f.relative_to(ROOT)}:{n}")
    assert bad == [], "\n".join(bad)


def test_the_allow_list_is_still_needed() -> None:
    stale = []
    for (rule, rel), _why in ALLOWED.items():
        if not (ROOT / rel).exists():
            continue  # the core edition has no othor_ee
        if not any(RULES[rule].search(x) for x in (ROOT / rel).read_text().splitlines()):
            stale.append(f"{rule}: {rel}")
    assert stale == [], "\n".join(stale)


def test_the_guard_catches_a_page_working_a_fact_out_again() -> None:
    before = {
        "age": 'days = int(f.get("days_open") or 1)',
        "tag": '"came_back": sum(1 for t in tags if t.startswith("Came back")),',
        "still open": 'head = f"Still open, day {days}: {title}"',
        "lead": "head = title.lead_headline(ranked)",
    }
    for rule, line in before.items():
        assert RULES[rule].search(line), rule
    assert RULES["tag"].search('day = re.search(r"day (\\d+)", tag)')
