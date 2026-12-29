# SPDX-License-Identifier: Apache-2.0
"""Each web process warms the runs people will open (0.61, speed; the load-time test of 18 Dec
2026: every deploy and every night left both web processes cold, so the first viewer of each page
paid 1–3 s, once per process).

A background thread, started with the web process, looks every few minutes for the latest sealed
run of each company someone signed in to in the last 7 days, and loads each new run's page index
(`run_cache`: the series index Sweep and Forecasts read, the points grouped by metric) into this
process's cache, newest activity first. It never blocks a request (its own thread, only file
reads), never writes anything (an index file that is missing or stale is left for the page to
build, as before), and stops at half of the cache's points so the pages' own entries are never
pushed out. Each run is loaded under its own file path, inside its company's runs folder, so one
company's run never fills another's cache key; the one cross-company read is the list of runs,
under a system scope, read only. Nothing here is a model call or a number shown."""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from othor.web import run_cache

log = logging.getLogger("othor.web.warm_runs")

FIRST = 45  # seconds after start: the templates' warm-up goes first
EVERY = 300  # then every five minutes (a night's new run is warmed within five minutes)
DAYS = 7  # a company someone signed in to in the last week
SHARE = 0.5  # at most this share of the cache's points


def _aware(t: dt.datetime) -> dt.datetime:
    return t if t.tzinfo is not None else t.replace(tzinfo=dt.UTC)


def active(
    seen: Iterable[tuple[uuid.UUID, dt.datetime | None]], now: dt.datetime, days: int = DAYS
) -> list[uuid.UUID]:
    """The companies seen signed in within `days`, the most recent first."""
    since = _aware(now) - dt.timedelta(days=days)
    rows = [(cid, _aware(at)) for cid, at in seen if at is not None and _aware(at) >= since]
    return [cid for cid, _ in sorted(rows, key=lambda r: r[1], reverse=True)]


class Warmer:
    """Loads each run's page index once per process (tried once, loaded or not)."""

    def __init__(self) -> None:
        self._tried: set[str] = set()

    def warm(self, paths: Iterable[Path]) -> int:
        """How many runs were loaded now."""
        n = 0
        for p in paths:
            if str(p) in self._tried:
                continue
            if run_cache.points_held() >= run_cache.POINTS * SHARE:
                break
            self._tried.add(str(p))
            n += run_cache.warm(p)
        return n


def latest_series(sf: Any, settings: Any, now: dt.datetime) -> list[Path]:
    """The series file of the latest sealed run of each active company, the most recent first."""
    import sqlalchemy as sa

    from othor.core.auth import last_seen_by_company
    from othor.core.tenancy import system_scope
    from othor.engine.models import DETECTING_KINDS, Run
    from othor.engine.store import RunFiles

    with sf() as s, system_scope("warm runs (read only)"):
        ids = active(last_seen_by_company(s), now)
        if not ids:
            return []
        last = (
            sa.select(Run.company_id, sa.func.max(Run.number).label("n"))
            .where(
                Run.company_id.in_(ids),
                Run.status.in_(("done", "partial")),
                Run.kind.in_(DETECTING_KINDS),
            )
            .group_by(Run.company_id)
            .subquery()
        )
        rows = s.execute(
            sa.select(Run.company_id, Run.id).join(
                last, sa.and_(Run.company_id == last.c.company_id, Run.number == last.c.n)
            )
        ).all()
        s.rollback()
    order = {cid: i for i, cid in enumerate(ids)}
    return [
        RunFiles(settings.runs_dir(cid), rid).series
        for cid, rid in sorted(rows, key=lambda r: order[r[0]])
    ]


def _loop(sf: Any, settings: Any, clock: Any) -> None:
    w = Warmer()
    time.sleep(FIRST)
    while True:
        try:
            n = w.warm(latest_series(sf, settings, clock()))
            if n:
                log.info("runs warmed", extra={"runs": n})
        except Exception:  # never stops the process; the pages load what they need, as before
            log.warning("runs not warmed", exc_info=True)
        time.sleep(EVERY)


def start(sf: Any, settings: Any, clock: Any) -> None:
    threading.Thread(
        target=_loop, args=(sf, settings, clock), name="othor-warm-runs", daemon=True
    ).start()
