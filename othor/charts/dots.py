# SPDX-License-Identifier: Apache-2.0
"""A finding's chart drawn in dots for Home's band (owner, 31 Dec 2026): the same stored
`ChartSpec` as the brief card's, its shape on a grid of COLS x ROWS places, brighter where the
finding is. A picture only: no figure, no axis, no word (the card under it has them), so it is
hidden from a screen reader. A kind with no clear shape in dots gives "" and the band shows its
words alone. The same chart always draws the same bytes; colours are the page's (`.wx-dots`)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from itertools import pairwise

from othor.charts.spec import ChartSpec, Series

COLS, ROWS = 40, 22
CELL = 8.5
FAINT, RANGE, SOFT, MID, BRIGHT = 0, 1, 2, 3, 4
SIZES = (2.0, 2.8, 3.4, 4.6, 6.2)  # a dot's width at each brightness, in px
Grid = dict[tuple[int, int], int]


def _day(x: str) -> int:
    return dt.date.fromisoformat(x[:10]).toordinal()


def _put(g: Grid, i: int, j: int, level: int) -> None:
    if 0 <= i < COLS and 0 <= j < ROWS:
        g[i, j] = max(level, g.get((i, j), -1))


def _at(pts: list[tuple[int, float]], x: float, *, step: bool) -> float | None:
    """The line's value at `x`: between its two points, or the one before it on a step chart."""
    if not pts or x < pts[0][0] or x > pts[-1][0]:
        return None
    for (a, va), (b, vb) in pairwise(pts):
        if a <= x < b:
            return va if step else va + (vb - va) * (x - a) / (b - a)
    return pts[-1][1]


def _place(vals: list[float], top: int = 1, bottom: int = ROWS - 2) -> Callable[[float], float]:
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    return lambda v: bottom - (v - lo) / span * (bottom - top)


def _scale(vals: list[float]) -> Callable[[float], int]:
    at = _place(vals)
    return lambda v: round(at(v))


def _lines(spec: ChartSpec) -> Grid:
    g: Grid = {}
    step = spec.kind == "step"
    lines = [s for s in spec.series if len(s.points) >= 2]
    if not lines:
        return g
    pts = {s.id: sorted((_day(x), v) for x, v in s.points) for s in lines}
    band = spec.band
    lower = sorted((_day(x), v) for x, v in band.lower) if band else []
    upper = sorted((_day(x), v) for x, v in band.upper) if band else []
    xs = [x for p in (*pts.values(), lower, upper) for x, _ in p]
    x0, x1 = min(xs), max(xs)
    shared = [v for s in lines if s.scale == "shared" for _, v in pts[s.id]]
    shared += [v for _, v in (*lower, *upper)]
    shared += [a.value for a in spec.annotations if a.type == "threshold" and a.value is not None]
    at = _place(shared) if shared else None
    ys = _scale(shared) if shared else None
    spread = band is not None and band.role != "muted"  # the range itself is the finding

    # the finding's own line bright: the emphasised one, else one coloured as news, else the first
    main = [s for s in lines if s.emphasis] or [s for s in lines if s.role in ("negative", "good")]
    main = main or lines[:1]

    def level(s: Series) -> int:
        return BRIGHT if s in main else SOFT

    last: dict[str, int] = {}
    for i in range(COLS):
        x = x0 + (x1 - x0) * i / (COLS - 1)
        lo, hi = _at(lower, x, step=False), _at(upper, x, step=False)
        if ys and lo is not None and hi is not None:
            a, b = ys(hi), ys(lo)
            for j in range(a, b + 1):  # the usual range: one even field, never a second line
                _put(g, i, j, SOFT if spread else RANGE)
            if band and band.emphasis:
                _put(g, i, a, BRIGHT)
                _put(g, i, b, BRIGHT)
        for s in lines:
            v = _at(pts[s.id], x, step=step)
            place = at if s.scale == "shared" else _place([p[1] for p in pts[s.id]])
            if v is None or place is None:
                continue
            was = last.get(s.id)
            rows = [place(p[1]) for p in pts[s.id]]
            flat = max(rows) - min(rows) < 1.5  # it moved less than the dots can show
            j = round(sum(rows) / len(rows) if flat else place(v))
            inside = lo is not None and hi is not None and lo <= v <= hi
            lit = MID if inside and s.scale == "shared" else level(s)  # bright where it left
            _put(g, i, j, lit)
            for k in range(min(j, was) + 1, max(j, was)) if was is not None else ():
                _put(g, i, k, lit)  # a steep stretch stays one line, without holes
            last[s.id] = j
            if len(lines) == 1 and not band:  # a line alone stands on its own ground
                for k in range(j + 1, ROWS - 1):
                    if i % 2 == 0:
                        _put(g, i, k, FAINT)
    for a in spec.annotations:
        if a.type == "threshold" and a.value is not None and ys:
            for i in range(0, COLS, 2):
                _put(g, i, ys(a.value), SOFT)
    return g


def _bars(vals: list[tuple[float, bool]]) -> Grid:
    """One upright bar a value, from a zero line; the second of each pair says it is the finding."""
    g: Grid = {}
    if not vals or not any(v for v, _ in vals):
        return g
    pitch = max(1, COLS // len(vals))
    if len(vals) * pitch > COLS:
        return {}
    wide = max(1, min(4, pitch - 1))
    left = (COLS - len(vals) * pitch + pitch - wide) // 2
    ys = _scale([0.0, *(v for v, _ in vals)])
    zero = ys(0.0)
    for k, (v, main) in enumerate(vals):
        end = ys(v)
        for i in range(left + k * pitch, left + k * pitch + wide):
            for j in range(min(end, zero), max(end, zero) + 1):
                _put(g, i, j, MID if main else SOFT)
            _put(g, i, end, BRIGHT if main else MID if v else FAINT)
    if min(v for v, _ in vals) < 0:
        for i in range(COLS):
            _put(g, i, zero, SOFT)
    return g


def _columns(spec: ChartSpec) -> Grid:
    vals = [(c.value, c.role not in ("muted", "edge")) for c in spec.categories]
    if not any(m for _, m in vals):
        vals = [(v, True) for v, _ in vals]
    return _bars(vals)


def _gap(spec: ChartSpec) -> Grid:
    """Each period's bar, then the empty stretch it stopped for: a floor of dots and no bars."""
    region = next((a for a in spec.annotations if a.type == "region" and a.from_ and a.to), None)
    pts = sorted((_day(x), v) for x, v in spec.series[0].points) if spec.series else []
    if not pts or region is None:
        return {}
    a, b = _day(region.from_ or ""), _day(region.to or "")
    x0, x1 = pts[0][0], max(b, pts[-1][0])
    gaps = [q[0] - p[0] for p, q in pairwise(pts)]
    wide = max(1, round(COLS * (min(gaps) if gaps else 7) / max(1, x1 - x0 + 1)) - 1)
    ys = _scale([0.0, *(v for _, v in pts)])
    at = lambda x: round((x - x0) / max(1, x1 - x0) * (COLS - 1))  # noqa: E731
    g: Grid = {}
    for x, v in pts:
        if v and not a <= x <= b:
            for i in range(at(x), at(x) + wide):
                for j in range(ys(v), ROWS - 1):
                    _put(g, i, j, BRIGHT if j == ys(v) else MID)
    for i in range(at(a), COLS):
        _put(g, i, ROWS - 2, MID)
        if i % 2 == 0:
            for j in range(3, ROWS - 2, 2):
                _put(g, i, j, FAINT)
    return g


def _share(spec: ChartSpec) -> Grid:
    """Each share as that much of a full-width bar, the rest of it faint; the first is now."""
    rows = spec.categories[:4]
    if not rows or any(not 0 <= c.value <= 1 for c in rows):
        return {}
    g: Grid = {}
    each = ROWS // len(rows)
    tall = max(2, min(7, each - 2))
    for k, c in enumerate(rows):
        top = k * each + (each - tall) // 2
        full = round(c.value * COLS)
        on = BRIGHT if k == 0 else MID
        for i in range(COLS):
            for j in range(top, top + tall):
                _put(g, i, j, (on if i == full - 1 else max(SOFT, on - 1)) if i < full else FAINT)
    return g


KINDS: dict[str, Callable[[ChartSpec], Grid]] = {
    "line": _lines,
    "sparkline": _lines,
    "step": _lines,
    "columns": _columns,
    "bars_contribution": _columns,
    "gap_block": _gap,
    "bars_share": _share,
}


def render_dots(spec: ChartSpec) -> str:
    """The chart's shape in dots, one path per brightness, or "" when it has none."""
    draw = KINDS.get(spec.kind)
    g = draw(spec) if draw else {}
    if not g:
        return ""
    w, h = COLS * CELL, ROWS * CELL
    paths = []
    for level, size in enumerate(SIZES):
        d = "".join(
            f"M{(i + 0.5) * CELL:g} {(j + 0.5) * CELL:g}h.01"
            for (i, j), at in sorted(g.items())
            if at == level
        )
        if d:
            paths.append(f'<path class="dot-{level}" stroke-width="{size:g}" d="{d}"/>')
    return (
        f'<svg class="wx-dots" viewBox="0 0 {w:g} {h:g}" width="{w:g}" height="{h:g}" '
        'aria-hidden="true" focusable="false"><defs><linearGradient id="wx-dots-ramp" '
        f'gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="{w:g}" y2="0">'
        '<stop class="ramp-a" offset="0"/><stop class="ramp-b" offset="0.18"/>'
        f'<stop class="ramp-c" offset="0.38"/></linearGradient></defs>{"".join(paths)}</svg>'
    )
