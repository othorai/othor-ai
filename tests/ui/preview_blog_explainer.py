# SPDX-License-Identifier: Apache-2.0
"""The night's own figures for "How Othor AI works, in five minutes" (Inside the product, explainer
for technical readers, 11 Dec 2026). Dev only, run by hand (needs the sample sources up):

    .venv/bin/python -m pytest tests/ui/preview_blog_explainer.py -p no:cacheprovider -o addopts=""

The sample company's night of 1 Nov 2026, no model. Writes tests/ui/blog_explainer_night.json:
every test the night ran (DetectorResult rows) by check and by what stopped it, the open
findings with their grade and money, and the brief issue as stored (title, items), plus the
brief and Sweep pages' text; full-page screenshots are not taken here."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "ui" / "blog_explainer_night.json"


def test_blog_explainer(night) -> None:  # noqa: F811
    from othor.briefs.models import BriefIssue
    from othor.core.tenancy import tenant_scope
    from othor.engine.models import DetectorResult, Finding

    _env, _h, cid, rid, svc = night
    out: dict[str, Any] = {"night": "2026-11-01"}
    with svc.sf() as s, tenant_scope(cid):
        rs = s.scalars(sa.select(DetectorResult).where(DetectorResult.run_id == rid)).all()
        out["tests"] = len(rs)
        out["with_p"] = sum(1 for r in rs if r.p_value is not None)
        out["passed"] = sum(1 for r in rs if r.passed)
        out["by_detector"] = dict(Counter(r.detector for r in rs))
        out["passed_by_detector"] = dict(Counter(r.detector for r in rs if r.passed))
        out["reasons"] = dict(Counter((r.reason_if_not or "")[:60] for r in rs if not r.passed))
        out["pools"] = dict(Counter(str((r.params or {}).get("pool")) for r in rs))
        out["pool_tests"] = sorted(
            {
                (str((r.params or {}).get("pool")), (r.params or {}).get("tests"))
                for r in rs
                if (r.params or {}).get("tests") is not None
            },
            key=str,
        )
        out["all"] = [
            {"detector": r.detector, "q": r.q_value, "passed": r.passed, "reason": r.reason_if_not}
            for r in rs
        ]
        out["results"] = [
            {
                "detector": r.detector,
                "series": r.series,
                "p": r.p_value,
                "q": r.q_value,
                "effect": r.effect,
                "money": r.money,
                "passed": r.passed,
                "reason": r.reason_if_not,
                "params": r.params,
            }
            for r in rs
            if r.passed
        ]
        fs = s.scalars(
            sa.select(Finding).where(Finding.run_id == rid, Finding.status == "open")
        ).all()
        out["findings"] = [
            {
                "fp": f.fingerprint,
                "detector": f.detector,
                "metric": f.metric,
                "breakdown": f.breakdown,
                "value": f.breakdown_value,
                "state": f.state,
                "confidence": f.confidence,
                "money": f.money,
                "body": f.body,
            }
            for f in fs
        ]
        issues = s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == rid)).all()
        out["issues"] = [
            {"title": i.title, "quiet": i.quiet, "body": i.body, "prose": i.prose} for i in issues
        ]
    OUT.write_text(json.dumps(_compact(out), indent=1, ensure_ascii=False) + "\n")


def _compact(o: dict[str, Any]) -> dict[str, Any]:
    """What the post and its figures read: the night's counts, the funnel from every test to the
    brief, and the worked example (the order-book concentration finding) as the brief and its
    finding show it. Money through the app's one formatter (fmt.money)."""
    from decimal import Decimal

    from othor.core import fmt

    bar = Decimal("0.01")
    cleared = [r for r in o["all"] if r["q"] is not None and Decimal(r["q"]) <= bar]
    small = [r for r in cleared if (r["reason"] or "").startswith("below materiality")]
    seen = [r for r in cleared if (r["reason"] or "").startswith("also seen as")]
    known = [r for r in cleared if (r["reason"] or "").startswith("suppressed by")]
    issue = o["issues"][0]["body"]
    ex = next(i for i in issue["items"] if i["detector"] == "concentration")
    res = next(r for r in o["results"] if r["detector"] == "concentration")
    f = next(x for x in o["findings"] if x["detector"] == "concentration")
    body, slots = f["body"], f["body"]["slots"]
    named = next(
        a for a in issue["actions"] if a.get("detector") == "missing_records" and a.get("who")
    )
    return {
        "night": o["night"],
        "source": "tests/ui/preview_blog_explainer.py: the sample's night of 1 Nov 2026, no model",
        "checks": sorted(o["by_detector"]),
        "tests": o["tests"],
        "pool": o["pool_tests"][0][1],
        "no_p": o["tests"] - o["with_p"],
        "cleared": len(cleared),
        "too_small": len(small),
        "same_finding": len(seen),
        "known_event": len(known),
        "findings": len(o["findings"]),
        "brief_items": len(issue["items"]),
        "in_sweep": issue["more_in_sweep"],
        "floor": fmt.money(Decimal("500000")),
        "example": {
            "title": ex["title"],
            "line": ex["line"],
            "word": fmt.state_word(ex["state"], ex["confidence"]),
            "term": fmt.state_term(ex["state"], ex["confidence"]),
            "money": fmt.money(Decimal(f["money"])),
            "money_basis": body["money_basis"],
            "rank": ex["rank"],
            "question": body["text"]["question"],
            "why_unseen": body["text"].get("why_unseen"),
            "p": res["p"],
            "q": res["q"],
            "one_in_p": int(round(1 / float(res["p"]), -3)),
            "params": {k: res["params"][k] for k in ("grain", "window", "top_n", "share")},
            "start": slots["start"],
            "period": slots["period"],
            "share_start": slots["share_start"],
            "share_now": slots["share_now"],
            "limit": slots["limit"],
            "top": [
                {"name": e["name"], "share": e["share"], "value": fmt.money(Decimal(e["value"]))}
                for e in body["evidence"][: int(slots["top_n"])]
            ],
            "next": [{"name": e["name"], "share": e["share"]} for e in body["evidence"][4:8]],
        },
        "named": {"text": named["text"], "who": named["who"], "money": named["money"]},
        "time": issue["time"],
    }
