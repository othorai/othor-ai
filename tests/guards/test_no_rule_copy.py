# SPDX-License-Identifier: Apache-2.0
"""No rule copy in visible text (owner, 8 Dec 2026; the "no rule copy" principle): the app never
tells the reader how its numbers are made ("Every number is computed …", "never written by a
model") in a page's or an email's plain copy. How a number is made lives in provenance, behind a
click: the (i) popovers and the PDF's appendix "how each number was computed" are allowed."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULE_COPY = re.compile(
    r"every (number|figure) (here )?is computed|computed from your sources|"
    r"computed by code from|never written by a model|no number is written by a model",
    re.I,
)
# provenance, one click away: the checks (i) on Home, the PDF appendix
ALLOWED = {
    ("othor/web/templates/components/home.html", "checks-info-foot"),
    ("othor/web/pdf/brief.html", "{{ run_footer }}"),
}
DIRS = ("othor/web/templates", "othor/web/pdf", "othor/mail/templates", "othor_ee")


def _templates() -> list[Path]:
    out: list[Path] = []
    for d in DIRS:
        base = ROOT / d
        if base.exists():
            out += sorted(p for p in base.rglob("*") if p.suffix in (".html", ".txt"))
    return out


def test_no_template_states_how_numbers_are_made() -> None:
    found = []
    for path in _templates():
        rel = str(path.relative_to(ROOT))
        text = re.sub(r"\{#.*?#\}", "", path.read_text(), flags=re.S)  # comments aren't copy
        for line in text.splitlines():
            if RULE_COPY.search(line) and not any(rel == f and mark in line for f, mark in ALLOWED):
                found.append(f"{rel}: {RULE_COPY.search(line).group(0)}")  # type: ignore[union-attr]
    assert found == [], found
