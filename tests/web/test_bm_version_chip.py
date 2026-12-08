# SPDX-License-Identifier: Apache-2.0
"""0.42 (owner, 27 Nov 2026): the Business Model page's version chip ("v2 · 27 Nov") follows
every in-place action that makes a new version: an in-place form lands on the page and othor.js
swaps the chip by its id ([data-follow]); the floor's htmx partial sends it out of band."""

from __future__ import annotations

import re
from pathlib import Path

from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_currency_floor import _floor
from tests.web.test_good_direction_web import _post
from tests.web.test_sweep_web import night  # noqa: F401

CHIP = re.compile(r'<span class="chip soft" id="bm-version" data-follow(?: [^>]*)?>v(\d+)')


def _chip(page: str) -> int:
    m = CHIP.search(page)
    assert m, "the header's version chip, with its id"
    return int(m.group(1))


def test_the_chip_follows_good_when_undo_and_the_floor(night):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    v = _chip(env.client.get(h + "/ontology").text)
    # Good when: an in-place form; the page it lands on carries the new chip
    r = _post(env, h, "/ontology/metric/dispatch_time/direction", {"good_when": "down"})
    assert r.status_code == 303
    landed = env.client.get(h + r.headers["location"]).text
    assert _chip(landed) == v + 1
    # Undo of that version: one more version, the chip follows again
    r = _post(env, h, f"/ontology/versions/{v + 1}/undo", {"back": "/ontology"})
    assert r.status_code == 303
    assert _chip(env.client.get(h + r.headers["location"]).text) == v + 2
    # the floor's partial (htmx): the chip out of band beside the row and its toast
    part = _floor(env, h, "3 lakh").text
    assert 'id="floor-row"' in part
    oob = re.search(
        r'<span class="chip soft" id="bm-version" data-follow hx-swap-oob="outerHTML">v(\d+)', part
    )
    assert oob and int(oob.group(1)) == v + 3


def test_othor_js_swaps_what_follows_the_page() -> None:
    js = (Path(__file__).parents[2] / "othor/web/static/js/othor.js").read_text()
    body = js.split("async function inplaceSubmit", 1)[1].split("\n}\n", 1)[0]
    assert 'querySelectorAll("[data-follow][id]")' in body and "doc.getElementById(el.id)" in body
