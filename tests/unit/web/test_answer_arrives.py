# SPDX-License-Identifier: Apache-2.0
"""#274 (0.47): a chat answer arrives softly, never as a jump: othor.js marks the answer that
replaces the working line, the CSS fades and lifts it in 150–250 ms, its chart's bars grow and
its table's rows fade in; reduced motion shows it at once. No library, no extra request."""

from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[3] / "othor" / "web"
CSS = (WEB / "styles" / "components.css").read_text()
JS = (WEB / "static" / "js" / "othor.js").read_text()


def test_the_answer_fades_and_rises_in_150_to_250_ms() -> None:
    m = re.search(r"\.ans\.is-arriving \{ animation: ans-arrive (\d+)ms", CSS)
    assert m and 150 <= int(m.group(1)) <= 250
    assert "@keyframes ans-arrive { from { opacity: 0; transform: translateY(" in CSS
    assert "@keyframes ans-grow-x" in CSS and "@keyframes ans-row" in CSS


def test_reduced_motion_shows_it_at_once() -> None:
    rule = next(x for x in CSS.split("\n") if "prefers-reduced-motion" in x and "is-arriving" in x)
    for sel in (".ans.is-arriving", ".ans-grow-x", ".ans-grow-y", ".ans-table tbody tr"):
        assert sel in rule
    assert "animation: none" in rule
    assert "if (REDUCED()) return;" in JS.split("const arrive = ", 1)[1].split("};", 1)[0]


def test_the_script_marks_only_the_answer_that_replaces_the_working_line() -> None:
    body = JS.split("const arrive = ", 1)[1].split("\n  };", 1)[0]
    assert 'document.documentElement.dataset.asking = "1"' in JS  # set when the line is sent
    assert 'n.querySelector(".ans-working")' in body  # a poll's working line isn't an answer
    assert 'ans.classList.add("is-arriving")' in body
    assert 'behavior: "smooth"' in body  # the thread scrolls, never jumps
    assert "fetch(" not in body  # no extra request
