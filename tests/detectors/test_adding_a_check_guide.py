# SPDX-License-Identifier: Apache-2.0
"""docs/adding-a-check.md quotes the worked example whole. If you change the example or its test,
change the guide to match: this fails until the guide shows the files as they are."""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).parent
GUIDE = HERE.parents[1] / "docs" / "adding-a-check.md"


def test_the_guide_shows_the_example_as_it_is():
    guide = GUIDE.read_text()
    for name in ("example_drop.py", "test_example_drop.py"):
        assert (HERE / name).read_text().strip() in guide, f"{GUIDE.name} no longer shows {name}"
