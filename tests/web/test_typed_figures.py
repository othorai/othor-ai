# SPDX-License-Identifier: Apache-2.0
"""Typed numbers (0.52, owner 6 Dec 2026) on the sample company's 1 Nov night:

- every figure a chart draws carries its unit: no bare "−1.40" bar, no "4.50" tick on a crore
  axis, no "0.60" (#317 d, #312, #294); a chart of counts may print bare whole numbers;
- a value and its range share one scale: never "₹99.1 L expected" beside "₹0.86–1.12 Cr" (#316);
- no figure has all-zero decimals ("14.0%", "100.0%", #294);
- no bare float or Decimal reaches a template: a page prints figures only as typed values.

Needs `make dev && make seed`.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

import pytest

from othor.web.templating import templates
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

SVG = re.compile(r"<svg\b[^>]*data-unit=\"(\w+)\"[^>]*>(.*?)</svg>", re.S)
TEXT = re.compile(r"<text\b[^>]*>(.*?)</text>", re.S)
BARE = re.compile(r"^[+−-]?[<]?[\d.,]+$")
UNITLESS = {"count", "ratio"}  # counts and plain numbers (an index, how closely two move)
ZEROS = re.compile(r"\d\.0+(?:%|×| ?(?:Cr|L|d|h|m)\b)")


def _pages(env: Any, h: str) -> dict[str, str]:
    got: dict[str, str] = {}
    for key, path in {"home": "/home", "sweep": "/sweep", "briefs": "/brief"}.items():
        r = env.client.get(h + path)
        assert r.status_code == 200, path
        got[key] = r.text
    bid = re.search(r'href="/brief/([0-9a-f-]{36})"', got["briefs"])
    assert bid
    got["issue"] = env.client.get(f"{h}/brief/{bid.group(1)}?view=full").text
    for fp in sorted(set(re.findall(r"/sweep/finding/([0-9a-f]{8,})", got["sweep"]))):
        r = env.client.get(f"{h}/sweep/finding/{fp}", headers={"HX-Request": "true"})
        assert r.status_code == 200, fp
        got[f"finding {fp[:8]}"] = r.text
    return got


def _labels(page: str) -> list[tuple[str, str]]:
    out = []
    for unit, body in SVG.findall(page):
        for t in TEXT.findall(body):
            t = re.sub(r"<[^>]+>", "", t).replace("&amp;", "&").strip()
            if re.search(r"\d", t):
                out.append((unit, t))
    return out


def test_every_chart_figure_carries_its_unit(night):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    bare, seen = [], 0
    for key, page in _pages(env, h).items():
        for unit, label in _labels(page):
            seen += 1
            if unit in UNITLESS:
                continue
            # a label's parts: a name ("Top 4"), a date ("31 Aug"), a figure ("₹0.94 Cr")
            for part in label.split(" · "):
                if BARE.match(part.strip()):
                    bare.append(f"{key}: {unit} chart: {label!r}")
    assert seen > 50, seen
    assert bare == [], "a chart figure without its unit:\n" + "\n".join(sorted(set(bare)))


VALUE_RANGE = re.compile(
    r"(?P<v>[₹$][\d.,]+(?P<vu> Cr| L|[KMB])?) (?:expected|against)[^()₹$]{0,60}"
    r"\((?:likely range )?(?P<r>[₹$][\d.,]+–[\d.,]+(?P<ru> Cr| L|[KMB])?)\)"
)


def _text(page: str) -> str:
    page = re.sub(r"<(script|style|svg)\b.*?</\1>", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)).replace("&amp;", "&")


def test_a_value_and_its_range_share_one_scale(night):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    pairs, mixed = 0, []
    for key, page in _pages(env, h).items():
        text = _text(page)
        assert not re.search(r"[₹$][\d.,]+ (?:Cr|L)–[₹$]", text), key  # '₹8.7 L–₹1.2 Cr'
        for m in VALUE_RANGE.finditer(text):
            pairs += 1
            if (m.group("vu") or "") != (m.group("ru") or ""):
                mixed.append(f"{key}: {m.group(0)}")
        assert not ZEROS.search(text), (key, ZEROS.search(text))
    assert pairs >= 2, pairs
    assert mixed == [], "a value and its range in two scales:\n" + "\n".join(mixed)


@pytest.fixture
def floats_shown() -> Any:
    """Every float or Decimal a template prints as it is (not through `show`)."""
    env = templates.env
    seen: list[str] = []
    was = env.finalize

    def finalize(v: Any) -> Any:
        if isinstance(v, (float, Decimal)) and not isinstance(v, bool):
            seen.append(repr(v))
        return v

    env.finalize = finalize
    env.cache.clear() if env.cache is not None else None
    try:
        yield seen
    finally:
        env.finalize = was
        env.cache.clear() if env.cache is not None else None


def test_no_bare_number_reaches_a_template(night, floats_shown):  # noqa: F811
    env, h, _cid, _rid, _svc = night
    _pages(env, h)
    assert floats_shown == [], f"printed as a bare number: {sorted(set(floats_shown))[:20]}"
