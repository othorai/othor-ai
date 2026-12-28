# SPDX-License-Identifier: Apache-2.0
"""0.61.17: the read-only check looks at more than it did, so a source connected before may be
refused when somebody tests it again. It stays connected and its nights go on (the nightly run
never tests a login again), and the line says so."""

from __future__ import annotations

import ast
import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors.models import Source
from othor.connectors.sql.scan import ConnectionCheck
from othor.core.tenancy import tenant_scope
from othor.jobs import scan_job

SAID = "This user can change data. Create a read-only user and try again."


@pytest.mark.parametrize("status", ["connected", "new"])
def test_a_refused_test_leaves_a_connected_source_running(
    session_factory: Any, two_companies: Any, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    cid, _ = two_companies
    with session_factory() as s, tenant_scope(cid):
        src = Source(name="dw", kind="postgres", status=status, config={})
        s.add(src)
        s.commit()
        s.refresh(src)
        s.expunge(src)
    monkeypatch.setattr(scan_job, "sql_creds", lambda a, b: None)
    monkeypatch.setattr(
        scan_job,
        "check_connection",
        lambda c: ConnectionCheck(False, SAID, 4, None, ("ROLE writer",)),
    )
    ctx = SimpleNamespace(
        sf=session_factory, clock=lambda: dt.datetime(2026, 12, 27, tzinfo=dt.UTC)
    )
    with tenant_scope(cid):
        scan_job._test(ctx, src, {})  # type: ignore[arg-type]
        with session_factory() as s:
            row = s.scalars(sa.select(Source).where(Source.id == src.id)).one()
            assert row.status == status and not row.last_test["ok"]
            said = row.last_test["message"]
    assert said.startswith(SAID)
    assert ("keeps being read every night" in said) == (status == "connected")


def test_the_check_runs_only_where_a_connection_is_tested() -> None:
    """Named nowhere else, so a stricter check can't stop a night."""
    root = Path(__file__).resolve().parents[3]
    users = set()
    for top in ("othor", "othor_ee"):
        for f in (root / top).rglob("*.py"):
            for n in ast.walk(ast.parse(f.read_text())):
                name = getattr(n, "id", None) or getattr(n, "attr", None)
                if isinstance(n, ast.Name | ast.Attribute) and name == "check_connection":
                    users.add(str(f.relative_to(root)))
    assert users == {"othor/jobs/scan_job.py"}
