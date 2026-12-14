# SPDX-License-Identifier: Apache-2.0
"""Home speed (8 Dec 2026): a web process compiles its templates when it starts, so its first Home
after a deploy doesn't (5.6–5.8 s on othor.ai on 7 Dec, two-thirds of it compiling)."""

from __future__ import annotations

from othor.web import templating


def _cached() -> set[str]:
    return {k[1] for k in templating.templates.env.cache.keys()}  # noqa: SIM118 - an LRUCache


def test_warm_compiles_every_page_template_homes_first() -> None:
    env = templating.templates.env
    names = env.list_templates(filter_func=lambda n: n.endswith(".html"))
    assert len(names) <= env.cache.capacity, "the cache must hold them all, or warming evicts"
    assert templating.warm() == len(names)
    assert {"home/home.html", "shells/app.html", "base.html"} <= _cached()
    assert set(names) <= _cached()
