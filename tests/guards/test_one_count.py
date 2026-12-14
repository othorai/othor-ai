# SPDX-License-Identifier: Apache-2.0
"""One figure, one place (0.48 F2): the counts shown on more than one page are defined once, in
`othor/figures.py`, and every page reads them there. This guard fails when a module counts them
again by the patterns pages used before (each pattern found by the 0.48 audit):

- recipients: an SQL count over `Recipient` (`select_from(Recipient)`, `count(Recipient.id)`).
- to review: an SQL count over `Proposal` (`select_from(Proposal)`).
- numbers: the listed rule spelled out (`.get("listed") is not False`, `.get("listed", True)`).
- checks: a sum over the checks that ran (`sum(1 for … in ("ran", "partly"))`).
- open findings: `rv.shown` filtered on `status == "open"` (the overlay's open findings).
- tests: a page reading a run's or issue's `"tests"` itself.
- watching: a watch's `breached_since` read by a page (the row is a later night's; the run's
  document goes through figures.watching_since / breached_since).
- weeks: a Monday worked out by hand (`x - timedelta(days=x.weekday())`).

The engine is where the counts come from (detect, sweep, orchestrator, periods): its modules are
the sources `figures` wraps and are not scanned, except where a page-side pattern applies. The
allow-list names each exception and why. Tests are not scanned.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("othor", "othor_ee")

RULES: dict[str, re.Pattern[str]] = {
    "recipients": re.compile(r"select_from\(Recipient\)|count\(Recipient\.id\)"),
    "to review": re.compile(r"select_from\(Proposal\)"),
    "numbers": re.compile(r"\.get\(\"listed\"\) is (not )?False|\.get\(\"listed\", True\)"),
    "checks": re.compile(r"sum\(\s*1\s+for\b[^\n]*in \(\"ran\", \"partly\"\)"),
    "open findings": re.compile(
        r"rv\.shown\b[^\n]*(\[\"status\"\]|\.get\(\"status\"\)) == \"open\""
    ),
    "tests": re.compile(r"\.get\(\"tests\"\)|\[\"tests\"\]"),
    "watching": re.compile(r"(?<!figures)\.breached_since\b|[\"']breached_since[\"']"),
    "weeks": re.compile(r"(\b[\w.]+) - dt\.timedelta\(days=\1\.weekday\(\)\)"),
}

# where each rule applies: the modules that show figures (pages, tools, mail, plug-ins' views)
PAGE_SIDE = ("othor/web/", "othor/tools/", "othor/mail/", "othor/chat/", "othor_ee/")
ONLY_PAGES = {"tests", "watching"}

# (rule, path): why it may
ALLOWED: dict[tuple[str, str], str] = {
    # the one place
    **{(rule, "othor/figures.py"): "the definitions" for rule in RULES},
    # the sources figures wraps
    ("weeks", "othor/engine/periods.py"): "period_start: the engine's week, figures.week_of",
    ("checks", "othor/briefs/weather.py"): (
        "the weather's stored facts (weather.json, hashed): what picked the scene; the page "
        "shows figures.checks"
    ),
    # a different thing with the same word
    ("tests", "othor/web/chat_cards_view.py"): "a provenance's test names, not a count",
    ("to review", "othor_ee/external_signals/view.py"): (
        "External Signals' own count of outside-link suggestions (`waiting`), defined once there"
    ),
}


def _files() -> list[Path]:
    out: list[Path] = []
    for top in SCANNED:
        for f in (ROOT / top).rglob("*.py"):
            rel = f.relative_to(ROOT).as_posix()
            if "/tests/" in rel or "/migrations/" in rel:
                continue
            out.append(f)
    return out


def _applies(rule: str, rel: str) -> bool:
    if rule in ONLY_PAGES:
        return rel.startswith(PAGE_SIDE)
    return not rel.startswith("othor/engine/") or rule == "weeks"


def test_counts_are_defined_once() -> None:
    bad = []
    for f in _files():
        rel = f.relative_to(ROOT).as_posix()
        text = f.read_text()
        for rule, pat in RULES.items():
            if not _applies(rule, rel) or (rule, rel) in ALLOWED:
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if pat.search(line) and not line.lstrip().startswith("#"):
                    bad.append(f"{rel}:{n}: {rule}: {line.strip()}")
    assert bad == [], "count it with othor.figures (one figure, one place, 0.48):\n" + "\n".join(
        bad
    )


def test_templates_read_no_watch_dates() -> None:
    """A template shows the since date a view passed it (figures.watching_since or
    breached_since), never the watch row's own."""
    bad = []
    for f in (ROOT / "othor").rglob("*.html"):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if "breached_since" in line:
                bad.append(f"{f.relative_to(ROOT)}:{n}")
    assert bad == [], "\n".join(bad)


def test_the_allow_list_is_still_needed() -> None:
    """Every exception still matches something: a stale one hides nothing and goes."""
    stale = []
    for (rule, rel), _why in ALLOWED.items():
        if rel == "othor/figures.py" or not (ROOT / rel).exists():
            continue  # the core edition has no othor_ee
        text = (ROOT / rel).read_text()
        if not any(RULES[rule].search(line) for line in text.splitlines()):
            stale.append(f"{rule}: {rel}")
    assert stale == [], "\n".join(stale)


def test_the_guard_catches_a_page_counting_again() -> None:
    """The patterns match what pages wrote before 0.48."""
    before = {
        "recipients": ".select_from(Recipient)",
        "numbers": 'if m.get("listed") is not False',
        "checks": 'ran = sum(1 for c in checks if c.get("status") in ("ran", "partly"))',
        "open findings": 'open_ = [f for f in rv.shown if f["status"] == "open"]',
        "tests": 'tests = int((doc.get("sweep") or {}).get("tests") or 0)',
        "watching": "rows = s.execute(sa.select(Watch.id, Watch.breached_since))",
        "weeks": "start = run_date - dt.timedelta(days=run_date.weekday())",
    }
    for rule, line in before.items():
        assert RULES[rule].search(line), rule
