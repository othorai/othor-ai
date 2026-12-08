# SPDX-License-Identifier: Apache-2.0
"""#324 (owner, 6 Dec 2026): a tab row wider than its panel scrolls sideways; clicking a tab that
was scrolled into view swapped the panel and the new tab row started at the left again. Every
.tabs bar (the brief's, Sweep's, the Business Model panel's, the finding panel's) keeps its place
across the in-place swaps and htmx's own, and its chosen tab stays in view. No library."""

from __future__ import annotations

from pathlib import Path

WEB = Path(__file__).resolve().parents[3] / "othor" / "web"
JS = (WEB / "static" / "js" / "othor.js").read_text()
BLOCK = JS.split("// Tab bars wider than the page", 1)[1].split("\n})();", 1)[0]


def test_every_in_place_swap_says_before_it_replaces_the_page() -> None:
    # panelGo (a panel, a tab inside it) and the in-place action both replace #main: each tells
    # the tab bars first, on the line before
    lines = JS.split("\n")
    swaps = [i for i, x in enumerate(lines) if "replaceWith(main)" in x]
    assert len(swaps) >= 2
    for i in swaps:
        assert 'new CustomEvent("othor:beforeswap")' in lines[i - 1], lines[i]


def test_the_bars_keep_their_place_by_key_and_bring_the_chosen_tab_into_view() -> None:
    for ev in ("othor:beforeswap", "htmx:beforeSwap", "othor:swapped", "htmx:afterSettle"):
        assert f'document.addEventListener("{ev}"' in BLOCK, ev
    assert "bar.dataset.scrollKey" in BLOCK  # a template may set its own data-scroll-key
    assert 'root.querySelectorAll(".tabs")' in BLOCK  # every tab bar, not one page's
    assert "bar.scrollLeft = kept.get(key)" in BLOCK
    assert 'bar.querySelector(".tab.is-on")' in BLOCK and "inView(bar, on)" in BLOCK
    assert "fetch(" not in BLOCK  # no extra request
