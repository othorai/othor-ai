# SPDX-License-Identifier: Apache-2.0
"""One person's data on request (#186) and the daily retention clean-up (#191), 28 Nov 2026:
export lists everything held about one email; erase deletes or anonymises it and refuses a super
admin; a removed member whose last company it was loses the account; the clean-up clears model
text after 90 days, old sessions, codes, invitations and contact requests, once a day."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa

from othor import people, retention
from othor.ai.models import ModelCall
from othor.briefs.models import Brief, Recipient
from othor.core.db import make_engine, make_session_factory
from othor.core.models import (
    AccessRequest,
    AppUser,
    AuthSession,
    Company,
    Invitation,
    LoginCode,
    Membership,
    PlatformEvent,
)
from othor.core.tenancy import system_scope, tenant_scope
from othor.migrations.runner import upgrade

NOW = dt.datetime(2026, 11, 28, 22, 0, tzinfo=dt.UTC)


@pytest.fixture
def world(tmp_path: Path):  # type: ignore[no-untyped-def]
    url = f"sqlite:///{tmp_path / 'p.db'}"
    upgrade(url)
    sf = make_session_factory(make_engine(url))
    with sf() as s, system_scope("test"):
        a = Company(slug="acme", name="Acme")
        b = Company(slug="beta", name="Beta")
        owner = AppUser(email="owner@acme.example", name="Olga Owner")
        priya = AppUser(email="priya@acme.example", name="Priya Rao")
        s.add_all([a, b, owner, priya])
        s.flush()
        a.workspace_id, b.workspace_id = a.id, b.id
        s.commit()
        ids = {"a": a.id, "b": b.id, "owner": owner.id, "priya": priya.id}
    with sf() as s, tenant_scope(ids["a"]):
        s.add(Membership(company_id=ids["a"], user_id=ids["owner"], role="owner"))
        s.add(Membership(company_id=ids["a"], user_id=ids["priya"], role="admin"))
        br = Brief(company_id=ids["a"], name="Leadership")
        s.add(br)
        s.flush()
        s.add(Recipient(company_id=ids["a"], brief_id=br.id, email="priya@acme.example",
                        name="Priya Rao", role="Head of Sales", added_by="owner"))  # fmt: skip
        s.commit()
    with sf() as s, system_scope("test"):
        s.add(AuthSession(company_id=ids["a"], workspace_id=ids["a"], user_id=ids["priya"],
                          token_hash="t1", expires_at=NOW + dt.timedelta(days=5),
                          last_seen_at=NOW, created_at=NOW, user_agent="Firefox"))  # fmt: skip
        s.add(LoginCode(email="priya@acme.example", purpose="signin", code_hash="c",
                        expires_at=NOW, resend_after=NOW))  # fmt: skip
        s.add(Invitation(code_hash="i1", email="priya@acme.example",
                         expires_at=NOW + dt.timedelta(days=3)))  # fmt: skip
        s.add(AccessRequest(name="Priya Rao", email="Priya@acme.example", company="Acme",
                            topic="sales", day="2026-11-01", created_at=NOW))  # fmt: skip
        s.commit()
    return sf, ids


def _count(sf, model, *where):  # type: ignore[no-untyped-def]
    with sf() as s, system_scope("test"):
        return s.scalar(sa.select(sa.func.count()).select_from(model).where(*where))


def test_export_lists_what_is_held_and_never_a_token(world) -> None:  # type: ignore[no-untyped-def]
    sf, _ids = world
    with sf() as s, system_scope("test"):
        out = people.held(s, " Priya@Acme.example ")
    text = json.dumps(out, default=str)
    assert out["account"]["name"] == "Priya Rao"
    assert out["memberships"] == [{"company": "acme", "role": "admin"}]
    assert out["sessions"][0]["company"] == "acme" and out["sessions"][0]["browser"] == "Firefox"
    assert out["sign_in_codes"] == 1 and len(out["invitations"]) == 1
    assert out["brief_recipient"][0]["brief"] == "Leadership"
    assert out["contact_requests"][0]["topic"] == "sales"
    assert "t1" not in text and '"c"' not in text  # no session token or code hash


def test_erase_removes_or_anonymises_and_logs_no_address(world) -> None:  # type: ignore[no-untyped-def]
    sf, ids = world
    with sf() as s, system_scope("test"):
        done = people.erase(s, "priya@acme.example", now=NOW)
        s.commit()
    assert done["account"] == 1 and done["memberships"] == 1 and done["contact_requests"] == 1
    assert _count(sf, AppUser, AppUser.id == ids["priya"]) == 0
    assert _count(sf, AuthSession, AuthSession.user_id == ids["priya"]) == 0
    assert _count(sf, LoginCode, LoginCode.email == "priya@acme.example") == 0
    assert _count(sf, Invitation, Invitation.email == "priya@acme.example") == 0
    with sf() as s, system_scope("test"):
        r = s.scalars(sa.select(Recipient)).one()
        assert r.email.endswith("@erased.invalid") and r.name == "" and r.status == "removed"
        pe = s.scalars(
            sa.select(PlatformEvent).where(PlatformEvent.action == "person.erased")
        ).one()
        assert "priya" not in json.dumps([pe.object_id, pe.after], default=str).lower()
        assert pe.object_id == people.ref("priya@acme.example")
        assert people.held(s, "priya@acme.example")["account"] is None


def test_erase_refuses_a_super_admin(world) -> None:  # type: ignore[no-untyped-def]
    sf, _ids = world
    with sf() as s, system_scope("test"), pytest.raises(people.PersonError) as e:
        people.erase(s, "owner@acme.example", now=NOW)
    assert e.value.code == "super_admin" and e.value.detail == "acme"


def test_removing_the_last_membership_forgets_the_account(world) -> None:  # type: ignore[no-untyped-def]
    sf, ids = world
    with sf() as s, tenant_scope(ids["b"]):  # a second company keeps the account alive
        s.add(Membership(company_id=ids["b"], user_id=ids["priya"], role="admin"))
        s.commit()
    with sf() as s, tenant_scope(ids["a"]):
        m = s.scalars(sa.select(Membership).where(Membership.user_id == ids["priya"])).one()
        s.delete(m)
        s.flush()
        assert people.forget_if_last(s, ids["priya"]) is False
        s.commit()
    assert _count(sf, AppUser, AppUser.id == ids["priya"]) == 1
    with sf() as s, tenant_scope(ids["b"]):
        m = s.scalars(sa.select(Membership).where(Membership.user_id == ids["priya"])).one()
        s.delete(m)
        s.flush()
        assert people.forget_if_last(s, ids["priya"]) is True
        s.commit()
    assert _count(sf, AppUser, AppUser.id == ids["priya"]) == 0
    assert _count(sf, AuthSession, AuthSession.user_id == ids["priya"]) == 0


def _call(sf, cid, at, output):  # type: ignore[no-untyped-def]
    with sf() as s, tenant_scope(cid):
        s.add(ModelCall(company_id=cid, prompt_id="brief", prompt_version="1", provider="x",
                        model_id="m", input_hash=uuid.uuid4().hex, input={"q": "names only"},
                        output=output, tokens_in=10, tokens_out=5, guard_result="passed",
                        created_at=at))  # fmt: skip
        s.commit()


def test_cleanup_clears_old_model_text_and_stale_rows_once_a_day(world) -> None:  # type: ignore[no-untyped-def]
    sf, ids = world
    _call(sf, ids["a"], NOW - dt.timedelta(days=91), "old words")
    _call(sf, ids["a"], NOW - dt.timedelta(days=95), None)
    _call(sf, ids["a"], NOW - dt.timedelta(days=10), "recent words")
    with sf() as s, system_scope("test"):
        s.add(AuthSession(company_id=ids["a"], workspace_id=ids["a"], user_id=ids["owner"],
                          token_hash="old", expires_at=NOW - dt.timedelta(days=1),
                          last_seen_at=NOW, created_at=NOW))  # fmt: skip
        s.add(AccessRequest(name="X", email="x@old.example", company="Old", day="2025-10-01",
                            created_at=NOW - dt.timedelta(days=400)))  # fmt: skip
        s.add(LoginCode(email="y@acme.example", purpose="signin", code_hash="d",
                        expires_at=NOW - dt.timedelta(days=3), resend_after=NOW))  # fmt: skip
        s.commit()
    assert retention.tick(sf, NOW.replace(hour=12)) is None  # before 21:00 UTC: not yet
    done = retention.tick(sf, NOW)
    assert done is not None
    assert done["model_call_text"] == 1 and done["model_call_inputs"] == 1
    assert done["sessions"] == 1 and done["contact_requests"] == 1 and done["sign_in_codes"] == 1
    with sf() as s, tenant_scope(ids["a"]):
        rows = {
            c.output: (c.input, c.tokens_in)
            for c in s.scalars(sa.select(ModelCall).order_by(ModelCall.created_at))
        }
    assert rows["recent words"] == ({"q": "names only"}, 10)
    assert None in rows and all(v[1] == 10 for v in rows.values())  # tokens kept for AI usage
    assert retention.tick(sf, NOW + dt.timedelta(minutes=5)) is None  # once a day
    assert _count(sf, PlatformEvent, PlatformEvent.action == retention.ACTION) == 1


def test_cleanup_clears_an_old_call_without_text_however_old_and_only_once(world) -> None:  # type: ignore[no-untyped-def]
    """#349: a refused or unavailable call's input is cleared after 90 days even when the first
    pass to see it comes weeks late (a stopped worker, rows from before the clean-up existed);
    a cleared row is not rewritten on the next night."""
    sf, ids = world
    for days in (95, 100, 400):
        _call(sf, ids["a"], NOW - dt.timedelta(days=days), None)
    done = retention.tick(sf, NOW)
    assert done is not None and done["model_call_inputs"] == 3
    with sf() as s, tenant_scope(ids["a"]):
        assert [c.input for c in s.scalars(sa.select(ModelCall))] == [{}, {}, {}]
    again = retention.tick(sf, NOW + dt.timedelta(days=1))
    assert again is not None and again["model_call_inputs"] == 0
