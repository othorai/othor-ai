# SPDX-License-Identifier: Apache-2.0
"""The night's own figures for "Our AI evals" (Built in the open, 26 Dec 2026, 17:00). Dev only, run
by hand (needs the sample sources up):

    .venv/bin/python -m pytest tests/ui/preview_blog_evals.py -p no:cacheprovider -o addopts=""

The sample company's night of 1 Nov 2026, no model, measured again on today's code. Writes
tests/ui/blog_26dec_evals_night.json: the night's counts from every test to the brief, and the
accounts listed under the night's first finding (South's fall) beside the same accounts summed
straight from the sample ledger (invoices less credit notes and rebates, October less September):
public issue #307, that a customer outside a number's top 50 keeps only part of its figure."""

from __future__ import annotations

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

import sqlalchemy as sa

from tests.integration.test_seed import ERP_ADMIN
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

OUT = Path(__file__).resolve().parent / "blog_26dec_evals_night.json"
BAR = Decimal("0.01")
LEDGER = """
SELECT c.name, SUM(CASE WHEN x.d >= '2026-10-01' THEN x.v ELSE -x.v END) FROM (
  SELECT customer_id, invoice_date d, net_amount v FROM erp_db.invoices
  UNION ALL SELECT customer_id, cn_date, -net_amount FROM erp_db.credit_notes
  UNION ALL SELECT customer_id, entry_date, -amount FROM erp_db.cost_ledger
    WHERE account_code = 4410
) x JOIN erp_db.customers c ON c.customer_id = x.customer_id
WHERE x.d >= '2026-09-01' AND x.d < '2026-11-01' GROUP BY c.name"""


def test_blog_evals(night) -> None:  # noqa: F811
    import othor
    from othor.briefs.models import BriefIssue
    from othor.core.tenancy import tenant_scope
    from othor.engine.models import DetectorResult, Finding

    _env, _h, cid, rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        rs = s.scalars(sa.select(DetectorResult).where(DetectorResult.run_id == rid)).all()
        fs = s.scalars(
            sa.select(Finding).where(Finding.run_id == rid, Finding.status == "open")
        ).all()
        issue = s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == rid)).first()
        assert issue is not None
        cleared = [r for r in rs if r.q_value is not None and Decimal(r.q_value) <= BAR]
        why = Counter((r.reason_if_not or "").split(" ")[0] for r in cleared)
        south = next(f for f in fs if f.detector == "net_hiding_gross")
        drill = south.body["slots"]["drill"]["rows"]
        out = {
            "night": "2026-11-01",
            "release": othor.__version__,
            "tests": len(rs),
            "checks": len({r.detector for r in rs}),
            "cleared": len(cleared),
            "too_small": why["below"],
            "same_finding": why["also"],
            "known_event": why["suppressed"],
            "findings": len(fs),
            "brief_items": len(issue.body["items"]),
            "first_finding": south.body["text"]["title"],
        }
    eng = sa.create_engine(ERP_ADMIN)
    with eng.connect() as c:
        ledger = {n: float(v) for n, v in c.execute(sa.text(LEDGER))}
    eng.dispose()
    out["accounts"] = [
        {
            "name": r["name"],
            "shown": round(float(r["change"]), 2),
            "ledger": round(ledger.get(r["name"], 0.0), 2),
        }
        for r in drill
    ]
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
