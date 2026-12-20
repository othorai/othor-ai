# SPDX-License-Identifier: Apache-2.0
"""The runs a web process warms (0.61, speed): the latest sealed run of a company signed in to
this week, read under a system scope without writing; its page index then serves the first page.
Needs `make dev && make seed`."""

from __future__ import annotations

import datetime as dt

from othor.engine.store import RunFiles
from othor.web import run_cache, warm_runs
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def test_the_latest_run_of_an_active_company_is_warmed(night):  # noqa: F811
    env, h, cid, rid, svc = night
    env.client.get(h + "/home")  # signed in now
    series = RunFiles(svc.settings.runs_dir(cid), rid).series
    assert warm_runs.latest_series(svc.sf, svc.settings, svc.clock()) == [series]
    later = svc.clock() + dt.timedelta(days=8)  # nobody signed in for a week: nothing to warm
    assert warm_runs.latest_series(svc.sf, svc.settings, later) == []
    run_cache.clear()
    assert warm_runs.Warmer().warm([series]) == 1
    assert run_cache.points_held() > 0
