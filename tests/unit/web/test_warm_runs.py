# SPDX-License-Identifier: Apache-2.0
"""Each web process warms the runs people will open (0.61, speed): the latest sealed run of each
company seen in the last 7 days has its page index loaded into the process's cache, in the
background, once per run; nothing is written (an index file that is missing or stale is left for
the page to build); one company's run never fills another's cache key; it stops well inside the
cache's points."""

from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path

from othor.engine import page_index
from othor.engine.store import write_points
from othor.web import run_cache, warm_runs
from tests.unit.engine.test_page_index import _pts


def _series(root: Path, company: str, run: str) -> Path:
    f = root / company / "runs" / run / "outputs" / "series.parquet"
    write_points(f, _pts())
    return f


def test_warm_loads_the_index_once_and_writes_nothing(tmp_path: Path, monkeypatch) -> None:
    run_cache.clear()
    a = _series(tmp_path, "a", "r1")
    b = _series(tmp_path, "b", "r2")  # no index file: left for the page to build
    page_index.build(a)
    before = sorted(p.name for p in tmp_path.rglob("*"))
    w = warm_runs.Warmer()
    assert w.warm([a, b]) == 1
    assert sorted(p.name for p in tmp_path.rglob("*")) == before  # nothing written
    assert not page_index.path_for(b).exists()
    # the page reads it from the cache: no file load
    monkeypatch.setattr(page_index, "load", lambda *_: (_ for _ in ()).throw(AssertionError))
    assert "net_revenue" in run_cache.by_metric(a)
    assert w.warm([a]) == 0  # once per run


def test_warm_keeps_inside_the_cache(tmp_path: Path, monkeypatch) -> None:
    run_cache.clear()
    paths = [_series(tmp_path, f"c{i}", f"r{i}") for i in range(4)]
    for p in paths:
        page_index.build(p)
    size = page_index.load(paths[0]).size
    monkeypatch.setattr(run_cache, "POINTS", size * 4)  # room for 4; warming stops at half
    assert warm_runs.Warmer().warm(paths) == 2


def test_the_runs_to_warm_are_active_companies_latest_sealed_runs() -> None:
    now = dt.datetime(2026, 12, 18, 6, tzinfo=dt.UTC)
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    seen = [(a, now - dt.timedelta(days=1)), (b, now - dt.timedelta(days=9)), (c, None)]
    assert warm_runs.active(seen, now) == [a]
