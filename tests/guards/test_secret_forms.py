# SPDX-License-Identifier: Apache-2.0
"""Guard (0.61.17): a form that takes a password or a key is a POST form in its own markup, so
what is typed never becomes part of an address, whatever the page's scripts do."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPEN = re.compile(
    r"<form\b(?P<tag>[^>]*)>|{%-?\s*call\s+el\(\s*['\"]form['\"](?P<call>.*?)%}", re.S
)
SECRET = re.compile(r"""["']password["']|name=["'](?:secret|api_key|token)["']""")


def forms(text: str) -> list[tuple[str, str]]:
    """(a form's opening tag, everything up to the next form)."""
    found = list(OPEN.finditer(text))
    ends = [m.start() for m in found[1:]] + ([len(text)] if found else [])
    return [(m.group(0), text[m.end() : e]) for m, e in zip(found, ends, strict=True)]


def test_a_form_with_a_secret_posts_without_scripts() -> None:
    seen, bad = 0, []
    for top in ("othor", "othor_ee", "othor_site"):
        for f in sorted((ROOT / top).rglob("*.html")):
            for tag, body in forms(f.read_text()):
                if not SECRET.search(body):
                    continue
                seen += 1
                if not re.search(r"""method=["']post|["']method["']\s*:\s*["']post""", tag, re.I):
                    bad.append(f"{f.relative_to(ROOT)}: {tag[:90]}")
    # at least the database and the model key forms, and the API form where the enterprise
    # edition is present (the open core has no othor_ee)
    assert seen >= (3 if (ROOT / "othor_ee").is_dir() else 2)
    assert bad == []
