# SPDX-License-Identifier: Apache-2.0
"""0.47.2 (ABG, 4 Dec): every watch read "Watching since 25 Nov" on the run of 24 Nov while the
brief said its alert had held since 22 Nov. A watch made after the nights that evaluated it (a
re-run of earlier nights) can't have started after them: Watching since is never later than the
run's own night, nor than the day its alert line was first crossed."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from unittest import mock

from othor.web import sweep_view as sv


def _rv(run_date: dt.date, watches: list[dict]) -> SimpleNamespace:
    return SimpleNamespace(run=SimpleNamespace(run_date=run_date), doc={"watches": watches})


def _w(wid: str, since: str, status: str, breached: str | None) -> dict:
    return {
        "id": wid,
        "label": wid,
        "threshold": "195",
        "direction": "above",
        "value": "369",
        "status": status,
        "owner_name": "",
        "since": since,
        "breached_since": breached,
    }


def test_watching_since_is_never_after_the_night_or_the_breach() -> None:
    rv = _rv(
        dt.date(2026, 11, 24),
        [
            _w("a", "2026-11-25", "breached", "2026-11-22"),
            _w("b", "2026-11-25", "within", None),
            _w("c", "2026-11-01", "breached", "2026-11-20"),
        ],
    )
    rows = [{**w, "row": SimpleNamespace(indicator={"kind": "value"})} for w in rv.doc["watches"]]
    with mock.patch.object(sv, "watch_rows", return_value=rows):
        got = {r["id"]: r["since"] for r in sv.watching(rv, None)}  # type: ignore[arg-type]
    assert got == {
        "a": dt.date(2026, 11, 22),  # the brief's "since 22 Nov"
        "b": dt.date(2026, 11, 24),  # the run's own night
        "c": dt.date(2026, 11, 1),  # started before: kept
    }
