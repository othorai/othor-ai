# SPDX-License-Identifier: Apache-2.0
"""The evening post of 29 Nov 2026, "Why Othor AI asks you questions": the sample company run night
by night (as tests/ui/og_night_capture.py and the 100-night check run it) up to a night when Home
asks "What happened with …?" about a customer other than Ravira Exports (the example of the 27-28
Nov posts; on 1 Nov Ravira is the only one). Dev only, run by hand (needs `make dev`):

    OTHOR_OG_NIGHT=unused OTHOR_OG_FROM=2026-07-25 OTHOR_OG_DATE=2026-07-30 \\
        PYTEST_XDIST_WORKER=blog .venv/bin/python -m pytest \\
        tests/ui/preview_blog_29nov_quiet.py -s -p no:cacheprovider -p no:xdist -o addopts=""

On 30 Jul 2026 Home asks "What happened with Tidewell Garments?" (silent since 2 Jul; the Leadership
brief's item 3 that morning, ₹5.13 L). Prints the night's open questions (kind, words, replies,
suggestions) and writes them to tests/ui/blog_29nov_quiet.json, read by
othor_site/scripts/make_blog_29nov_figures.py."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from othor.ontology.models import Question
from tests.ui import og_night_capture as og
from tests.web.conftest import make_env

ROOT = Path(__file__).resolve().parents[2]


def test_quiet_customer_night(tmp_path: Path) -> None:
    night = og.NIGHT
    with make_env(tmp_path) as env:
        cid = og._run_nights(env)
        env.clock.t = dt.datetime.combine(night, dt.time(3, 0), tzinfo=dt.UTC)  # 8:30 AM IST
        svc = env.app.state.services  # type: ignore[attr-defined]
        with svc.sf() as s, tenant_scope(cid):
            qs = [
                {
                    "kind": q.kind,
                    "text": q.text,
                    "why": q.why,
                    "replies": q.quick_replies,
                    "entity": (q.subject or {}).get("entity"),
                    "needs": (q.subject or {}).get("needs"),
                    "cards": [
                        {"label": c.get("label"), "sub": c.get("sub")}
                        for c in (q.subject or {}).get("suggestions") or []
                    ],
                }
                for q in s.scalars(
                    sa.select(Question).where(Question.status == "open").order_by(Question.rank_key)
                )
            ]
    # kept in tests/ui/blog_29nov.json beside the 1 Nov night's counts (preview_blog_29nov.py
    # keeps this key when it writes the file again)
    path = ROOT / "tests" / "ui" / "blog_29nov.json"
    data = json.loads(path.read_text()) if path.is_file() else {}
    data["quiet_night"] = {"night": night.isoformat(), "questions": qs}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(data["quiet_night"], indent=2, ensure_ascii=False))
