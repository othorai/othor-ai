# SPDX-License-Identifier: Apache-2.0
"""Every colour in components.css is a theme token (#236), so a dark theme (#237) changes only
theme.css. A fixed hex or rgba() may appear only where a custom property is defined: the
weather panels' --wx-* values are tokens of their own."""

from __future__ import annotations

import re
from pathlib import Path

STYLES = Path(__file__).resolve().parents[2] / "othor" / "web" / "styles"
FIXED = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(")
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def _fixed() -> list[str]:
    css = re.sub(r"/\*.*?\*/", "", (STYLES / "components.css").read_text(), flags=re.S)
    bad = []
    for sel, body in RULE.findall(css):
        for decl in body.split(";"):
            prop = decl.split(":", 1)[0].strip()
            if FIXED.search(decl) and not prop.startswith("--"):
                bad.append(f"{sel.strip()[:60]} {{ {decl.strip()[:80]} }}")
    return bad


def test_every_colour_is_a_token() -> None:
    assert _fixed() == []


def test_the_guard_sees_a_fixed_colour(tmp_path, monkeypatch) -> None:
    (tmp_path / "components.css").write_text(
        ".a { --wx-panel: #E6E9F0; color: var(--color-ink); }\n"
        ".b { background: #FAFCFE; }\n.c { box-shadow: 0 1px 2px rgba(16, 32, 44, .04); }"
    )
    import sys

    monkeypatch.setattr(sys.modules[__name__], "STYLES", tmp_path)
    assert [b.split(" {")[0] for b in _fixed()] == [".b", ".c"]
