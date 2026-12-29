# SPDX-License-Identifier: Apache-2.0
"""A finding's "Add to a brief" options (0.61, speed): where it would rank tomorrow is read
without making every point of the run. Which items a brief carries and their order never read
the run's points (they draw its tiles, charts and What's ahead), so the ranking with none is the
ranking with all of them, for every brief and with the finding added. Needs `make dev && make
seed`."""

from __future__ import annotations

import pytest

from othor.briefs import edit, service, step
from othor.core.tenancy import tenant_scope
from othor.engine.findings import pattern_of
from othor.engine.store import read_json, read_points
from othor.web import brief_view as bvw
from othor.web import run_cache
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def test_the_ranking_is_the_same_without_the_runs_points(night, monkeypatch):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        run, spec, files = bvw.run_parts(s, svc.settings)
        points = read_points(files.series)
        options = run_cache.scope_options(spec, files.series)
        found = [
            f for f in read_json(files.outputs / "findings.json") or [] if f["status"] == "open"
        ]
        assert found
        checked = 0
        for b in service.active(s):
            v = service.current(s, b)
            body = edit.clean(dict(v.body), spec, options)
            for f in found[:6]:
                version = {**body, "pinned": [*body["pinned"], pattern_of(f)], "id": str(b.id),
                           "number": v.number, **bvw._default(b)}  # fmt: skip
                full = step.preview(files, spec, run.run_date, version, points)
                none = step.preview(files, spec, run.run_date, version, [])
                assert [i["fingerprint"] for i in full.get("items") or []] == [
                    i["fingerprint"] for i in none.get("items") or []
                ]
                checked += 1
        assert checked
        # and the options are drawn without asking for every point
        run_cache.clear()
        monkeypatch.setattr(run_cache, "points", lambda *_a: pytest.fail("every point made"))
        got = bvw.add_options(s, svc.settings, found[0])
        assert got and any("tomorrow" in r for r in got)
