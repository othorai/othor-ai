# SPDX-License-Identifier: Apache-2.0
"""What pages read from a run's stored points (M15.1; from the load test of 25 Nov 2026, through
the run's page index file).

A sealed run's points are read by pages as the series index Sweep reads, the points grouped by
metric that the Ontology's and the brief's tiles read, and each metric's breakdown values. All
three come from the run's page index (`othor.engine.page_index`): a file the worker writes after
the seal, loaded in milliseconds, making Python objects only for the metrics and series a page
shows. A run sealed before that file existed has it built here once, and written.

A loaded index is kept in this process, newest last, for at most SIZE runs and POINTS points
(shared by all companies): a run pushed out costs one small file read, not a rebuild. Keyed by
path, size and modification time like `store.read_points_cached`, so a rewritten file is read
again. The engine never reads from here.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from othor.engine import page_index
from othor.engine.detectors.base import SeriesIndex
from othor.engine.store import Point

SIZE = 32  # runs; a miss is one small file read since the page index (25 Nov 2026)
POINTS = 2_000_000  # and at most this many points (a run's Points are made as pages ask)
_CACHE: OrderedDict[tuple[str, int, int], page_index.PageIndex] = OrderedDict()
_LOCK = threading.Lock()  # a page's threads share the cache


def clear() -> None:
    with _LOCK:
        _CACHE.clear()
        _MEMO.clear()


def _index(path: Path) -> page_index.PageIndex | None:
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    with _LOCK:
        got = _CACHE.get(key)
        if got is not None:
            _CACHE.move_to_end(key)
            return got
    got = page_index.load_or_build(path)
    with _LOCK:
        _CACHE[key] = got
        _CACHE.move_to_end(key)
        while len(_CACHE) > 1 and (
            len(_CACHE) > SIZE or sum(v.size for v in _CACHE.values()) > POINTS
        ):
            _CACHE.popitem(last=False)
    return got


def points_held() -> int:
    """The points of the runs held now."""
    with _LOCK:
        return sum(v.size for v in _CACHE.values())


def warm(path: Path) -> bool:
    """Load a run's page index into the cache ahead of its first page (0.61, `warm_runs`): from
    its file only, never built or written here (a missing or stale file is left for the page).
    Whether it was loaded now."""
    try:
        st = path.stat()
    except FileNotFoundError:
        return False
    key = (str(path), st.st_mtime_ns, st.st_size)
    with _LOCK:
        if key in _CACHE:
            return False
    try:
        got = page_index.load(path)
    except (page_index.Stale, FileNotFoundError):
        return False
    with _LOCK:
        if key not in _CACHE:
            _CACHE[key] = got
            _CACHE.move_to_end(key, last=False)  # the oldest end: a page's own entry stays
            while len(_CACHE) > 1 and (
                len(_CACHE) > SIZE or sum(v.size for v in _CACHE.values()) > POINTS
            ):
                _CACHE.popitem(last=False)
    return True


def series_index(path: Path) -> SeriesIndex:
    """The run's series, as the detectors index them (read only by pages)."""
    idx = _index(path)
    return SeriesIndex(()) if idx is None else idx.series_index


def by_metric(path: Path) -> Mapping[str, tuple[Point, ...]]:
    """The run's points grouped by metric, in their stored order."""
    idx = _index(path)
    return {} if idx is None else idx.by_metric


def points(path: Path) -> list[Point]:
    """Every point of the run, in the series file's order, as `store.read_points` reads them
    (a step run on a page: Edit brief's preview)."""
    idx = _index(path)
    return [] if idx is None else list(idx.all_points())


def numbers_watched(path: Path) -> int | None:
    """Billing's Numbers watched for the run (`figures.numbers_watched`), from the index's arrays
    and kept per run (0.61: it made every point of the run, 1.5–2.9 s cold on othor.ai); None
    without a series file. Nothing is added to the run's sealed outputs."""
    from othor import figures

    idx = _index(path)
    if idx is None:
        return None
    return memo(path, ("numbers_watched",), lambda: figures.numbers_watched(idx.watch_rows()))


def breakdown_values(path: Path) -> dict[str, list[str]]:
    """Each breakdown's values as the run stored them, sorted (People's places,
    `members.view.known_values`), from the index's arrays and kept per run (0.61: it made every
    point of the run); {} without a series file."""
    idx = _index(path)
    if idx is None:
        return {}
    got = memo(path, ("breakdown_values",), idx.breakdown_values)
    return {b: sorted(v) for b, v in sorted(got.items())}


def scope_options(spec: dict[str, Any], path: Path) -> dict[str, list[str]]:
    """Edit a brief's breakdown values (`briefs.edit.scope_options`), from the run's month
    values."""
    from othor.briefs import edit

    idx = _index(path)
    return edit.scope_options_from(spec, {} if idx is None else idx.month_values())


# Results a page computes from a sealed run that are costly and the same on every load, such as
# a brief's preview for "Add to a brief" (#151: it ran the brief's whole step on each load of an
# open finding's page). Keyed by the run's series file (path, modification time, size) and the
# caller's key, so a rewritten run is computed again; at most MEMO_SIZE results, newest last.
MEMO_SIZE = 256
_MEMO: OrderedDict[tuple[Any, ...], Any] = OrderedDict()


def memo[T](path: Path, key: tuple[Any, ...], make: Callable[[], T]) -> T:
    try:
        st = path.stat()
        full = (str(path), st.st_mtime_ns, st.st_size, *key)
    except FileNotFoundError:
        return make()
    with _LOCK:
        if full in _MEMO:
            _MEMO.move_to_end(full)
            return cast(T, _MEMO[full])
    got = make()
    with _LOCK:
        _MEMO[full] = got
        while len(_MEMO) > MEMO_SIZE:
            _MEMO.popitem(last=False)
    return got


def remember[T](key: tuple[Any, ...], make: Callable[[], T]) -> T:
    """A page result kept in this process under a key that names everything it reads (0.61:
    Home's Recently resolved, keyed by the company, its issues and its last recorded change), in
    the same bounded store as `memo`. The caller's key must change whenever the result would."""
    full = ("remember", *key)
    with _LOCK:
        if full in _MEMO:
            _MEMO.move_to_end(full)
            return cast(T, _MEMO[full])
    got = make()
    with _LOCK:
        _MEMO[full] = got
        while len(_MEMO) > MEMO_SIZE:
            _MEMO.popitem(last=False)
    return got
