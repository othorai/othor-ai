# SPDX-License-Identifier: Apache-2.0
"""The sample company's night of 1 Nov 2026, run on this code with no model, for the 16:00 post of
14 Dec 2026 ("Data observability vs business signals"). Dev only, run by hand (needs `make dev`):

    .venv/bin/python -m pytest tests/ui/preview_blog_14dec_night.py -s -p no:cacheprovider \
        -o addopts=""

Writes tests/ui/blog_14dec_night.json: the night's findings in the shape of
marketing/demo/shots/sweep.json (detector, status, state, money, text), so the post's numbers
(othor_site/scripts/blog_14dec_observability_numbers.py) read today's night, not a stored run
written by an older release."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "ui" / "blog_14dec_night.json"
KEYS = (
    "detector",
    "metric",
    "breakdown_value",
    "status",
    "state",
    "confidence",
    "money",
    "money_basis",
    "text",
)


def test_blog_14dec_night(night) -> None:  # noqa: F811
    from othor.engine.store import RunFiles, read_json

    _env, _h, cid, rid, svc = night
    files = RunFiles(svc.settings.runs_dir(cid), rid)
    found: list[dict[str, Any]] = read_json(files.outputs / "findings.json") or []
    out = {
        "run_date": "2026-11-01",
        "source": "tests/ui/preview_blog_14dec_night.py: the sample night of 1 Nov 2026, no model",
        "findings": [{k: f.get(k) for k in KEYS} for f in found],
    }
    OUT.write_text(json.dumps(out, default=str, indent=1, ensure_ascii=False) + "\n")
    print(OUT, sum(1 for f in found if f.get("status") == "open"), "open findings")
