# SPDX-License-Identifier: Apache-2.0
"""Names from a company's data never become markup (security report, 24 Dec 2026). A component's
extra attributes are a dict, each value escaped by `ui.attrs_html`, or a fixed string; a banner or
callout escapes its words unless the template marks its own fixed markup safe. A template that
joins a value into an attribute string, or prints one raw, fails here."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from othor.web.templating import templates

ROOT = Path(__file__).resolve().parents[2]
FILES = sorted(
    p
    for top in ("othor/web/templates", "othor_ee", "othor_site/templates")
    for p in (ROOT / top).rglob("*.html")
)
PLANTED = 'x" hx-post="/planted" hx-trigger="load" y="<img src=x>'


def _argument(text: str, at: int) -> str:
    """The expression after `attrs=`, up to its comma or closing bracket."""
    depth, quote, i = 0, "", at
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "'\"":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif c == "," and depth == 0:
            break
        i += 1
    return text[at:i].strip()


def _joined(expr: str) -> bool:
    if expr.startswith("{"):
        return False  # a dict: escaped value by value
    return bool(re.search(r"[~+%|]", re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", "", expr)))


def test_no_value_is_joined_into_an_attribute_string() -> None:
    bad = []
    for p in FILES:
        text = p.read_text()
        for m in re.finditer(r"\battrs\s*=\s*", text):
            if _joined(_argument(text, m.end())):
                bad.append(f"{p.relative_to(ROOT)}:{text.count(chr(10), 0, m.start()) + 1}")
    assert bad == [], "give attrs a dict, so each value is escaped:\n" + "\n".join(bad)


def test_attributes_are_printed_raw_in_one_place() -> None:
    raw = [
        str(p.relative_to(ROOT)) for p in FILES if re.search(r"attrs\s*\|\s*safe", p.read_text())
    ]
    assert raw in ([], ["othor/web/templates/components/ui.html"])


def test_the_guard_sees_a_joined_string() -> None:
    assert _joined("""'aria-label="Good when for ' ~ d.name ~ '"'""")
    assert not _joined("""'hx-vals="50%" aria-label="A ~ B"'""")
    assert not _joined('{"aria-label": "Good when for " ~ d.name}')


def _render(source: str, **values: object) -> str:
    return templates.env.from_string(source).render(**values)


def test_a_planted_number_name_stays_a_label() -> None:
    row = {
        "id": "1", "key": "rev", "name": PLANTED, "kind": "Good direction", "text": "t", "why": "",
        "changes": "", "from": "", "confidence": "High", "pick": "up", "choices": [("up", "Up")],
        "can_range": False, "low": "", "high": "", "unit": "", "times": None,
    }  # fmt: skip
    html = _render(
        '{% from "components/ontology.html" import direction_row %}{{ direction_row(d) }}', d=row
    )
    assert 'hx-post="' not in html and "<img" not in html
    assert 'aria-label="Good when for x&#34; hx-post=&#34;/planted' in html


@pytest.mark.parametrize(
    "call",
    [
        'text_input("n", attrs={"aria-label": v})',
        'text_area("n", attrs={"aria-label": v})',
        'suffix_input("n", "N", attrs={"aria-label": v})',
        'select("n", [], attrs={"aria-label": v})',
        'listbox("n", [], attrs={"aria-label": v})',
        'toggle("n", attrs={"data-x": v})',
    ],
)
def test_every_form_control_escapes_its_attributes(call: str) -> None:
    html = _render('{% import "components/forms.html" as f %}{{ f.' + call + " }}", v=PLANTED)
    assert 'hx-post="' not in html and "<img" not in html and "/planted" in html


@pytest.mark.parametrize("call", ['banner("warn", v)', 'callout(v, "warn")'])
def test_banners_and_callouts_escape_their_words(call: str) -> None:
    source = '{% import "components/blocks.html" as b %}{{ b.' + call + " }}"
    html = _render(source, v="Sheet <img src=x hx-get=/planted>")
    assert "<img" not in html and "Sheet &lt;img" in html
