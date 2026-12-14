# SPDX-License-Identifier: Apache-2.0
"""Fixes 0.42.1 (a design partner's Leadership brief PDFs of 27 Nov 2026), reproduced on the sample
company. Dev only, run by hand; needs `make dev && make seed` (the sample MySQL and Postgres).

Phase `build` makes the 1 Nov night (as tests/web/test_sweep_web.py does) into a kept folder and
turns it into the partner's shape, as 0.42.0 stored it: the customer entity takes an insurer's words
(partner banks issue policies), the night's findings are the group gone quiet plus two steps in
weekly net revenue on two regions (the same week, so text version 1 words them alike) and a
good-news step; the Leadership issue is made again from those findings by the run's own rules,
and the source read is stamped 9:15 PM (a night re-run in the evening). Phase `render` exports
the Leadership brief PDF from that folder and its text (pypdf). Run `build` once with the code
before the fixes, render there for "before", then render again with the fixes for "after":

    OTHOR_0421_PHASE=build OTHOR_0421_DIR=/tmp/w .venv/bin/python -m pytest \\
        tests/ui/preview_brief_fixes_0421.py -s -p no:cacheprovider -o addopts=""
    OTHOR_0421_PHASE=render OTHOR_0421_DIR=/tmp/w OTHOR_0421_OUT=~/Desktop/... (same command)
"""

from __future__ import annotations

import copy
import datetime as dt
import io
import os
import uuid
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa

from othor.core.models import Company
from othor.core.tenancy import tenant_scope
from tests.web.test_chat_web import need_sources, sample  # noqa: F401

PHASE = os.environ.get("OTHOR_0421_PHASE", "")
ROOT = Path(os.environ.get("OTHOR_0421_DIR", str(Path.home() / "othor-0421-world")))
OUT = Path(os.path.expanduser(os.environ.get("OTHOR_0421_OUT", str(ROOT / "out"))))
AT = dt.datetime(2026, 11, 1, 3, 0, tzinfo=dt.UTC)

BANK_WORDS = {
    "noun": "partner bank",
    "plural": "partner banks",
    "did": "issued a policy",
    "doing": "issuing policies",
    "event": "policy",
}


def _step(fp: str, region: str, before: str, after: str, money: str | None, **slots: Any) -> dict:
    return {
        "fingerprint": fp,
        "detector": "changepoint",
        "metric": "net_revenue",
        "family": "net_revenue",
        "breakdown": "region",
        "breakdown_value": region,
        "direction": "up" if Decimal_(after) > Decimal_(before) else "down",
        "state": "measured",
        "confidence": None,
        "status": "open",
        "change": "Open · day 61",
        "days_open": 61,
        "first_seen": {"date": "2026-09-01"},
        "money": money,
        "money_basis": f"step in net_revenue in {region} from 2026-08-31",
        "entities": [],
        "reasons": [],
        "p_value": "1E-6",
        "q_value": "1E-5",
        "reconstructed_only": False,
        "series": [f"net_revenue|week|region|{region}"],
        "version": "1",
        "window": ["2026-08-31", "2026-10-26"],
        "slots": {
            "before": before,
            "after": after,
            "change_week": "2026-08-31",
            "change_date": "2026-09-02",
            "delta": str(Decimal_(after) - Decimal_(before)),
            "weeks_held": 8,
            "unit": "inr",
            **slots,
        },
    }


def Decimal_(v: str) -> Any:
    from decimal import Decimal

    return Decimal(v)


def _build(env: Any, sample: Any) -> None:  # noqa: F811
    from othor.briefs import step
    from othor.briefs.models import BriefIssue
    from othor.briefs.rules import brief_rules, sealed_in
    from othor.briefs.values import figure_style
    from othor.core import fmt
    from othor.engine import sweep_text
    from othor.engine.models import Finding, Run, RunStep
    from othor.engine.orchestrator import CONTEXT
    from othor.engine.store import RunFiles, read_json, write_json
    from othor.ontology.models import Spec
    from tests.web.test_sweep_web import build_night

    cid, rid = build_night(env, sample)
    svc = env.app.state.services
    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        files = RunFiles(svc.settings.runs_dir(cid), run.id)
        context = read_json(files.inputs / CONTEXT) or {}
        style, rules_v = context.get("figure_style"), context.get("brief_rules")
        row = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one()
        spec = copy.deepcopy(row.compiled)
        spec["probes"]["entities"]["customer"]["words"] = BANK_WORDS
        # the Business Model's words for the entity: a spec of their own (specs are append-only),
        # as a Business Model change would compile it; the run reads that spec
        mine_spec = Spec(
            ontology_version=row.ontology_version,
            compiler_version=row.compiler_version + "-insurer",
            compiled=spec,
            hash="0421" + row.hash[4:],
            content_hash=row.content_hash,
        )
        s.add(mine_spec)
        s.flush()
        run.spec_id = mine_spec.id
        found = read_json(files.outputs / "findings.json") or []
        quiet = [
            f for f in found if f["detector"] == "missing_records" and f["state"] == "measured"
        ]
        quiet[0]["change"] = "Open · day 61"
        quiet[0]["days_open"] = 61
        mine = [
            *quiet,
            _step("south-step", "South", "31000000", "25000000", "31000000"),
            _step("north-step", "North", "30000000", "24800000", "25000000"),
            _step(
                "east-good",
                "East",
                "20000000",
                "23690000",
                None,
                good_news=True,
                good_step="3690000",
            ),
            _step(
                "west-good",
                "West",
                "21000000",
                "24770000",
                None,
                good_news=True,
                good_step="3770000",
            ),
        ]
        with fmt.money_style("INR"), figure_style(style):
            for f in mine:
                f.pop("chart", None)
                f["text"] = sweep_text.words(f, spec)
        write_json(files.outputs / "findings.json", mine)
        s.execute(sa.delete(Finding).where(Finding.run_id == run.id))
        for f in mine:
            s.add(
                Finding(
                    run_id=run.id,
                    fingerprint=f["fingerprint"],
                    detector=f["detector"],
                    metric=f["metric"],
                    breakdown=f["breakdown"],
                    breakdown_value=f["breakdown_value"],
                    state=f["state"],
                    confidence=f["confidence"],
                    money=f["money"],
                    status=f["status"],
                    change=f["change"],
                    first_seen_run=run.number,
                    days_open=f.get("days_open", 0),
                    series_version=None,
                    body=f,
                )
            )
        # every item changed in the last week, so none leaves for "Still open"
        for b in context.get("briefs") or []:
            b["previous"] = [{"fingerprint": f["fingerprint"], "since": "2026-10-30"} for f in mine]
        write_json(files.inputs / CONTEXT, context)
        with (
            fmt.money_style("INR"),
            figure_style(style),
            brief_rules(sealed_in(context, "brief_rules")),
        ):
            doc = step.from_files(files, spec, run.run_date)
        for got in doc["issues"]:
            issue = s.scalars(
                sa.select(BriefIssue).where(
                    BriefIssue.run_id == run.id,
                    BriefIssue.brief_id == uuid.UUID(str(got["brief_id"])),
                )
            ).first()
            if issue is not None:
                issue.body = got["issue"]
                issue.title = got["issue"]["title"]
        # a night re-run in the evening: the source read at 9:15 PM IST
        for st in s.scalars(sa.select(RunStep).where(RunStep.run_id == run.id)):
            if st.name.startswith("read:"):
                st.ended_at = dt.datetime(2026, 11, 1, 15, 45, tzinfo=dt.UTC)
        s.commit()
        print("built", ROOT, "style", style, "rules", rules_v)
    (ROOT / "ids.txt").write_text(f"{cid}\n{rid}\n")


def _render(env: Any) -> None:
    from pypdf import PdfReader

    from othor.briefs import service
    from othor.briefs.models import BriefIssue
    from othor.web import brief_pdf
    from othor.web import brief_view as bvw

    cid, rid = (ROOT / "ids.txt").read_text().split()
    svc = env.app.state.services
    import uuid

    cid_u, rid_u = uuid.UUID(cid), uuid.UUID(rid)
    with svc.sf() as s, tenant_scope(cid_u):
        company = s.scalars(sa.select(Company).where(Company.id == cid_u)).one()
        brief = next(b for b in service.active(s) if b.is_default)
        issue = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.run_id == rid_u, BriefIssue.brief_id == brief.id)
        ).one()
        bv = bvw.load(s, svc.settings, brief.id, issue.date, issue.date, issue_id=issue.id)
        data = brief_pdf.build(s, svc.settings, company, bv, charts=True, appendix=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "leadership-1-nov.pdf").write_bytes(data)
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)
    (OUT / "leadership-1-nov.txt").write_text(text)
    print("rendered", OUT)


@pytest.mark.skipif(PHASE not in ("build", "render"), reason="dev only: set OTHOR_0421_PHASE")
def test_phase(sample, need_sources):  # noqa: F811
    from tests.web.conftest import make_env

    ROOT.mkdir(parents=True, exist_ok=True)
    with make_env(ROOT, at=AT) as env:
        if PHASE == "build":
            _build(env, sample)
        else:
            _render(env)
