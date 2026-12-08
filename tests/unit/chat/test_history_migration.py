# SPDX-License-Identifier: Apache-2.0
"""0049_chat_history (0.43): plain ADD COLUMN on SQLite and Postgres; the company's shared Ask
thread becomes its super admin's first conversation, titled by code from its first question;
the Questions thread stays the company's; down and up again."""

from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa

from othor.migrations.runner import downgrade, upgrade
from tests.conftest import _pg_reachable, _pg_test_url, require_services


@pytest.fixture(params=["sqlite", "postgres"])
def bare_url(request: pytest.FixtureRequest, tmp_path: Path) -> str:
    if request.param == "sqlite":
        return f"sqlite:///{tmp_path / 'm.db'}"
    if not _pg_reachable():
        require_services("metadata Postgres (localhost:5442)")
    return _pg_test_url()


def test_the_shared_ask_thread_goes_to_the_super_admin(bare_url: str) -> None:
    upgrade(bare_url, "0048_bm_document")
    eng = sa.create_engine(bare_url)
    md = sa.MetaData()
    md.reflect(eng, only=["company"])
    U, D = sa.Uuid(), sa.DateTime(timezone=True)

    def tab(name: str, *cols: str) -> sa.TableClause:
        typed = {
            "id": U,
            "company_id": U,
            "workspace_id": U,
            "user_id": U,
            "thread_id": U,
            "created_at": D,
        }
        return sa.table(name, *(sa.column(c, typed.get(c, sa.String())) for c in cols))

    co = sa.table(
        "company",
        *(sa.column(c.name, U if c.name == "id" else c.type) for c in md.tables["company"].columns),
    )
    co_cols = md.tables["company"].columns
    au = tab("app_user", "id", "email", "created_at")
    mb = tab("membership", "id", "company_id", "workspace_id", "created_at", "user_id", "role")
    th = tab(
        "chat_thread",
        "id",
        "company_id",
        "workspace_id",
        "created_at",
        "purpose",
        "subject",
        "status",
    )
    msg = sa.table(
        "chat_message",
        *(sa.column(c, U) for c in ("id", "company_id", "workspace_id", "thread_id")),
        sa.column("created_at", D),
        sa.column("role", sa.String()),
        sa.column("text", sa.Text()),
        sa.column("applied", sa.Boolean()),
    )
    cid, owner, admin = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    ask, qs = uuid.uuid4(), uuid.uuid4()
    now = dt.datetime(2026, 11, 20, 4, 0, tzinfo=dt.UTC)
    with eng.begin() as c:
        row = {"id": cid, "slug": "indigothread", "name": "Indigo Thread Co."}
        for col in co_cols:  # every other NOT NULL column without a default gets a value
            if col.name in row or col.nullable or col.server_default is not None:
                continue
            row[col.name] = (
                now
                if isinstance(col.type, sa.DateTime)
                else (
                    0
                    if isinstance(col.type, sa.Integer)
                    else ("" if isinstance(col.type, sa.String) else False)
                )
            )
        c.execute(co.insert().values(row))
        c.execute(au.insert().values(id=owner, email="uk@indigothread.example", created_at=now))
        c.execute(au.insert().values(id=admin, email="ravi@indigothread.example", created_at=now))
        for uid, role, at in ((owner, "owner", now), (admin, "admin", now + dt.timedelta(days=1))):
            c.execute(
                mb.insert().values(
                    id=uuid.uuid4(),
                    company_id=cid,
                    workspace_id=cid,
                    created_at=at,
                    user_id=uid,
                    role=role,
                )
            )
        for tid, subject in ((ask, "ask"), (qs, "questions")):
            c.execute(
                th.insert().values(
                    id=tid,
                    company_id=cid,
                    workspace_id=cid,
                    created_at=now,
                    purpose="othor",
                    subject=subject,
                    status="open",
                )
            )
        for i, (role, text) in enumerate(
            (("user", "Who holds most of the order book?\nAnd why?"), ("ai", "Four customers."))
        ):
            c.execute(
                msg.insert().values(
                    id=uuid.uuid4(),
                    company_id=cid,
                    workspace_id=cid,
                    created_at=now + dt.timedelta(seconds=i),
                    thread_id=ask,
                    role=role,
                    text=text,
                    applied=False,
                )
            )
    upgrade(bare_url)
    t2 = sa.table(
        "chat_thread",
        sa.column("subject", sa.String()),
        sa.column("user_id", U),
        sa.column("title", sa.String()),
        sa.column("deleted_at", D),
    )
    with eng.connect() as c:
        rows = {r.subject: r for r in c.execute(sa.select(t2))}
    assert rows["ask"].user_id == owner and rows["ask"].title == "Who holds most of the order book?"
    assert rows["ask"].deleted_at is None
    assert rows["questions"].user_id is None and rows["questions"].title is None
    names = {i["name"] for i in sa.inspect(eng).get_indexes("chat_thread")}
    assert "ix_chat_thread_user" in names
    downgrade(bare_url, "0048_bm_document")
    cols = {c["name"] for c in sa.inspect(eng).get_columns("chat_thread")}
    assert not {"user_id", "title", "deleted_at"} & cols
    upgrade(bare_url)
    eng.dispose()
