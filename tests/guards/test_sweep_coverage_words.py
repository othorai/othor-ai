# SPDX-License-Identifier: Apache-2.0
"""docs/07 "What Sweep covers, in words" (owner, 29 Nov 2026): "looks across your numbers and
their breakdowns", never "every metric and every breakdown", "every number and breakdown" (30
Nov 2026), "every metric and breakdown" or "every number and its breakdowns" (1 Dec 2026): the
checks apply where they fit and only what survives the chance correction is reported. Video
captions (.vtt) match the recorded audio and are left as recorded."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OVERCLAIM = re.compile(
    r"every\s+(confirmed\s+)?(metric|number)\s+(and|×|x|across|by)\s+every\s+breakdown"
    # "every number and breakdown" says the same (30 Nov 2026)
    r"|every\s+(confirmed\s+)?number\s+(and|×|x|across|by)\s+breakdown"
    # "every metric and breakdown" and "every number and its breakdowns" too (1 Dec 2026)
    r"|every\s+(confirmed\s+)?(metric|number)\s+(and|×|x|across|by)\s+(its\s+|their\s+)?breakdowns?"
    r"|every\s+breakdown\s+of\s+it"
    # "every number a company has confirmed and every breakdown of those numbers" (22 Dec 2026)
    r"|every\s+(metric|number)\b[^.]{0,60}?\band\s+every\s+breakdown",
    re.I,
)
SUFFIXES = {".py", ".html", ".md", ".txt", ".j2"}
SKIP = ("tests/guards/test_sweep_coverage_words.py", "docs/07-ui-system.md")


def _files() -> list[Path]:
    out = []
    for top in ("othor", "othor_ee", "othor_site", "export"):
        base = ROOT / top
        if not base.exists():
            continue
        for f in base.rglob("*"):
            rel = f.relative_to(ROOT).as_posix()
            if f.suffix in SUFFIXES and "/tests/baseline/" not in rel and rel not in SKIP:
                out.append(f)
    readme = ROOT / "README.md"
    return [*out, readme] if readme.exists() else out


def test_no_copy_says_every_metric_and_every_breakdown() -> None:
    bad = []
    for f in _files():
        for n, line in enumerate(f.read_text(errors="ignore").splitlines(), 1):
            if OVERCLAIM.search(line):
                bad.append(f"{f.relative_to(ROOT)}:{n}")
    assert bad == []


def test_the_guard_sees_the_phrase() -> None:
    assert OVERCLAIM.search("Othor AI tests every metric and every breakdown, every night")
    assert OVERCLAIM.search("Every confirmed number and every breakdown of it is tested.")
    assert OVERCLAIM.search("Every number and breakdown, checked every night")
    assert OVERCLAIM.search("Every check on every number and every breakdown, every night.")
    assert OVERCLAIM.search("It tests every confirmed number and breakdown with 11 checks")
    assert OVERCLAIM.search("Tests every metric and breakdown every night")
    assert OVERCLAIM.search("11 checks on every confirmed metric and breakdown, every night")
    assert OVERCLAIM.search("Othor AI looks across every number and its breakdowns every night")
    assert not OVERCLAIM.search("looks across your numbers and their breakdowns every night")
    assert not OVERCLAIM.search("Every check looks across your numbers and their breakdowns")
