# SPDX-License-Identifier: Apache-2.0
"""The template cache holds every template (0.61, speed). Jinja's default of 400 overflowed at
0.58 (416 templates; 435 on 18 Dec 2026, the website's grow with every post), so the start-up
warm-up pushed Home's own templates out and each process recompiled them on first view. This
fails when the app's, its plug-ins' and the website's templates near the cache's size: raise
`TEMPLATE_CACHE_SIZE` then, don't drop the check."""

from __future__ import annotations

from pathlib import Path

from othor.web import templating

ROOT = Path(__file__).resolve().parents[2]
HEADROOM = 0.75  # fail at three quarters full: room for a few months of posts


def _template_files() -> list[Path]:
    """Every file under a `templates` folder of the core, the plug-ins and the website (more than
    the web environment loads: the emails' own environments are counted too, to be safe)."""
    found: list[Path] = []
    for pkg in ("othor", "othor_ee", "othor_site"):
        base = ROOT / pkg
        if not base.is_dir():  # the public repository has no othor_ee / othor_site
            continue
        for folder in base.rglob("templates"):
            if folder.is_dir() and "tests" not in folder.parts:
                found += [f for f in folder.rglob("*") if f.is_file()]
    return found


def test_cache_is_well_above_the_template_count() -> None:
    cache = templating.templates.env.cache
    assert cache is not None, "a template cache is needed (none recompiles every page)"
    capacity = cache.capacity
    assert capacity == templating.TEMPLATE_CACHE_SIZE
    count = len(_template_files())
    assert count > 100, "the scan found the templates"
    assert count <= capacity * HEADROOM, (
        f"{count} templates against a cache of {capacity}: raise TEMPLATE_CACHE_SIZE in "
        "othor/web/templating.py"
    )
