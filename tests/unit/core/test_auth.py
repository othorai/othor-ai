# SPDX-License-Identifier: Apache-2.0
"""Email codes, sessions and the signup handoff (docs/01 §2, boards 1c/1d)."""

import contextvars
import datetime as dt
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.core import auth
from othor.core.crypto import InstanceKey
from othor.core.models import AppUser, AuthSession, LoginCode
from othor.core.signing import BadSignature, Signer
from othor.core.tenancy import system_scope

T0 = dt.datetime(2026, 11, 4, 9, 0, tzinfo=dt.UTC)
Ids = tuple[uuid.UUID, uuid.UUID]


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> dt.datetime:
        return self.t

    def tick(self, **kw: float) -> None:
        self.t += dt.timedelta(**kw)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def key(tmp_path: Path) -> InstanceKey:
    return InstanceKey.load_or_create(tmp_path / "k", allow_create=True)


@pytest.fixture
def svc(session_factory: sessionmaker[Session], key: InstanceKey, clock: Clock) -> auth.AuthService:
    return auth.AuthService(session_factory, key, clock=clock)


def test_code_is_six_digits_and_stored_hashed(
    svc: auth.AuthService, session_factory: sessionmaker[Session], two_companies: Ids
) -> None:
    a, _ = two_companies
    issued = svc.issue_code("UK@indigothread.example", "signin", company_id=a)
    assert len(issued.code) == 6 and issued.code.isdigit()
    with session_factory() as s:
        row = s.scalars(sa.select(LoginCode)).one()
    assert row.email == "uk@indigothread.example"
    assert issued.code not in row.code_hash
    assert row.expires_at == T0 + dt.timedelta(minutes=10)


def test_verify_once(svc: auth.AuthService, two_companies: Ids) -> None:
    a, _ = two_companies
    issued = svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    svc.verify_code("uk@indigothread.example", "signin", issued.code, company_id=a)
    with pytest.raises(auth.NoCode):
        svc.verify_code("uk@indigothread.example", "signin", issued.code, company_id=a)


def test_code_is_bound_to_company_and_purpose(svc: auth.AuthService, two_companies: Ids) -> None:
    a, b = two_companies
    issued = svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    with pytest.raises(auth.NoCode):
        svc.verify_code("uk@indigothread.example", "signin", issued.code, company_id=b)
    with pytest.raises(auth.NoCode):
        svc.verify_code("uk@indigothread.example", "signup", issued.code)


def test_wrong_code_counts_down_then_locks_15_minutes(
    svc: auth.AuthService, clock: Clock, two_companies: Ids
) -> None:
    a, _ = two_companies
    issued = svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    wrong = "000000" if issued.code != "000000" else "111111"
    for left in (4, 3, 2, 1):
        with pytest.raises(auth.WrongCode) as e:
            svc.verify_code("uk@indigothread.example", "signin", wrong, company_id=a)
        assert e.value.attempts_left == left
    with pytest.raises(auth.Locked) as e2:
        svc.verify_code("uk@indigothread.example", "signin", wrong, company_id=a)
    assert e2.value.until == T0 + dt.timedelta(minutes=15)
    with pytest.raises(auth.Locked):  # even the right code, and no new code while locked
        svc.verify_code("uk@indigothread.example", "signin", issued.code, company_id=a)
    with pytest.raises(auth.Locked):
        svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    clock.tick(minutes=15, seconds=1)
    fresh = svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    svc.verify_code("uk@indigothread.example", "signin", fresh.code, company_id=a)


def test_expires_after_10_minutes(svc: auth.AuthService, clock: Clock, two_companies: Ids) -> None:
    a, _ = two_companies
    issued = svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    clock.tick(minutes=10, seconds=1)
    with pytest.raises(auth.Expired):
        svc.verify_code("uk@indigothread.example", "signin", issued.code, company_id=a)


def test_resend_after_45_seconds_replaces_the_old_code(
    svc: auth.AuthService, clock: Clock, two_companies: Ids
) -> None:
    a, _ = two_companies
    first = svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    clock.tick(seconds=30)
    with pytest.raises(auth.ResendTooSoon) as e:
        svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    assert e.value.seconds_left == 15
    clock.tick(seconds=15)
    second = svc.issue_code("uk@indigothread.example", "signin", company_id=a)
    if first.code != second.code:
        with pytest.raises((auth.WrongCode, auth.NoCode)):
            svc.verify_code("uk@indigothread.example", "signin", first.code, company_id=a)
    svc.verify_code("uk@indigothread.example", "signin", second.code, company_id=a)


def test_hourly_cap_per_email(svc: auth.AuthService, clock: Clock, two_companies: Ids) -> None:
    a, _ = two_companies
    for _ in range(auth.MAX_CODES_PER_HOUR):
        svc.issue_code("uk@indigothread.example", "signin", company_id=a)
        clock.tick(seconds=46)
    with pytest.raises(auth.TooManyCodes):
        svc.issue_code("uk@indigothread.example", "signin", company_id=a)


def test_signup_code_carries_payload(svc: auth.AuthService) -> None:
    issued = svc.issue_code("new@acme.in", "signup", payload={"name": "A", "company": "Acme"})
    row = svc.verify_code("new@acme.in", "signup", issued.code)
    assert row.payload == {"name": "A", "company": "Acme"}


def _user(sf: sessionmaker[Session]) -> uuid.UUID:
    with sf() as s, system_scope("test"):
        return s.scalars(
            sa.select(AppUser.id).where(AppUser.email == "uk@indigothread.example")
        ).one()


def test_session_slides_and_expires(
    svc: auth.AuthService, clock: Clock, session_factory: sessionmaker[Session], two_companies: Ids
) -> None:
    a, _ = two_companies
    uid = _user(session_factory)
    token = svc.create_session(uid, a, "pytest")
    assert svc.session_for(token).company_id == a  # type: ignore[union-attr]
    clock.tick(days=29)
    assert svc.session_for(token) is not None  # renewed: 30 days from now
    clock.tick(days=29)
    assert svc.session_for(token) is not None
    clock.tick(days=31)
    assert svc.session_for(token) is None
    with session_factory() as s:
        assert token not in s.scalars(sa.select(AuthSession.token_hash)).one()


def test_a_session_ends_90_days_after_the_sign_in(
    svc: auth.AuthService, clock: Clock, two_companies: Ids, session_factory: sessionmaker[Session]
) -> None:
    """0.61.17: used every day, a session still ends; the devices list ends it at the same time."""
    a, _ = two_companies
    uid = _user(session_factory)
    token = svc.create_session(uid, a, "pytest")
    for _ in range(3):
        clock.tick(days=29)
        assert svc.session_for(token) is not None  # in use, so it goes on
    clock.tick(days=2, hours=23)  # day 89, 23:00
    assert svc.session_for(token) is not None
    assert len(svc.live_sessions(uid, a)) == 1
    clock.tick(hours=1)  # day 90
    assert svc.session_for(token) is None
    assert svc.live_sessions(uid, a) == []


def test_a_session_from_before_the_limit_ends_at_its_next_use(
    svc: auth.AuthService, clock: Clock, two_companies: Ids, session_factory: sessionmaker[Session]
) -> None:
    a, _ = two_companies
    uid = _user(session_factory)
    token = svc.create_session(uid, a, "pytest")
    with session_factory() as s, system_scope("test"):  # renewed long ago under the old rule
        row = s.scalars(sa.select(AuthSession)).one()
        row.created_at = clock() - dt.timedelta(days=200)
        s.commit()
    assert svc.session_for(token) is None


def test_the_one_time_reads_lock_their_row(
    svc: auth.AuthService, session_factory: sessionmaker[Session], two_companies: Ids
) -> None:
    """0.61.17: of two requests at once with one hand-off or one invitation, the second waits for
    the first and finds it used (SQLite writes one at a time; PostgreSQL needs the row's lock)."""
    from sqlalchemy.dialects import postgresql

    a, _ = two_companies
    uid = _user(session_factory)
    seen: list[str] = []

    def watch(state: Any) -> None:
        if state.is_select:
            seen.append(str(state.statement.compile(dialect=postgresql.dialect())))

    handoff = svc.create_handoff(uid, a)
    _, code = svc.create_invitation("asha@indigothread.example")
    sa.event.listen(session_factory, "do_orm_execute", watch)
    try:
        svc.redeem_handoff(handoff, a)
        assert any("auth_session" in q and "FOR UPDATE" in q for q in seen)
        with session_factory() as s, s.begin():
            svc.use_invitation(s, code, "asha@indigothread.example", a)
        assert any("FROM invitation" in q and "FOR UPDATE" in q for q in seen)
    finally:
        sa.event.remove(session_factory, "do_orm_execute", watch)


def test_sign_out_and_sign_out_everywhere(
    svc: auth.AuthService, session_factory: sessionmaker[Session], two_companies: Ids
) -> None:
    a, _ = two_companies
    uid = _user(session_factory)
    t1, t2, t3 = (svc.create_session(uid, a, "x") for _ in range(3))
    svc.revoke(t1)
    assert svc.session_for(t1) is None and svc.session_for(t2) is not None
    assert svc.revoke_all(uid) == 2
    assert svc.session_for(t2) is None and svc.session_for(t3) is None


def test_handoff_is_single_use_60_seconds_and_company_bound(
    svc: auth.AuthService, clock: Clock, session_factory: sessionmaker[Session], two_companies: Ids
) -> None:
    a, b = two_companies
    uid = _user(session_factory)
    h = svc.create_handoff(uid, a)
    assert svc.session_for(h) is None  # a handoff token is not a session
    with pytest.raises(auth.BadHandoff):
        svc.redeem_handoff(h, b)
    token = svc.redeem_handoff(h, a)
    assert svc.session_for(token) is not None
    with pytest.raises(auth.BadHandoff):
        svc.redeem_handoff(h, a)
    late = svc.create_handoff(uid, a)
    clock.tick(seconds=61)
    with pytest.raises(auth.BadHandoff):
        svc.redeem_handoff(late, a)


def test_csrf_double_submit() -> None:
    t = auth.new_csrf_token()
    assert auth.csrf_ok(t, t)
    assert not auth.csrf_ok(t, auth.new_csrf_token())
    assert not auth.csrf_ok(t, None) and not auth.csrf_ok(None, None)


# --- guesses sent at the same moment (othor-ai #333) --------------------------------------------


def _at_once(n: int, call: Callable[[int], object]) -> list[object]:
    """`call(i)` from n threads released together; each one's result or the AuthError it raised."""
    gate = threading.Barrier(n)

    def one(i: int) -> object:
        gate.wait(timeout=20)
        try:
            return call(i)
        except auth.AuthError as e:
            return e

    with ThreadPoolExecutor(n) as pool:
        ctxs = [contextvars.copy_context() for _ in range(n)]
        return [f.result() for f in [pool.submit(c.run, one, i) for i, c in enumerate(ctxs)]]


@pytest.mark.parametrize("db_url", ["postgres"], indirect=True)
def test_guesses_at_the_same_moment_share_one_limit(
    svc: auth.AuthService, two_companies: Ids
) -> None:
    a, _ = two_companies
    good = svc.issue_code("uk@indigothread.example", "signin", company_id=a).code
    bad = [f"{(int(good) + 1 + i) % 1_000_000:06d}" for i in range(12)]
    got = _at_once(
        12, lambda i: svc.verify_code("uk@indigothread.example", "signin", bad[i], company_id=a)
    )
    left = sorted(e.attempts_left for e in got if isinstance(e, auth.WrongCode))
    assert left == [1, 2, 3, 4]  # each guess counted, none on another's old count
    assert sum(isinstance(e, auth.Locked) for e in got) == 8
    with pytest.raises(auth.Locked):
        svc.verify_code("uk@indigothread.example", "signin", good, company_id=a)


@pytest.mark.parametrize("db_url", ["postgres"], indirect=True)
def test_a_right_code_at_the_same_moment_signs_in_once(
    svc: auth.AuthService, two_companies: Ids
) -> None:
    a, _ = two_companies
    good = svc.issue_code("uk@indigothread.example", "signin", company_id=a).code
    got = _at_once(
        8, lambda i: svc.verify_code("uk@indigothread.example", "signin", good, company_id=a)
    )
    assert sum(isinstance(r, LoginCode) for r in got) == 1
    assert sum(isinstance(r, auth.NoCode) for r in got) == 7


def test_a_token_with_other_letters_is_refused_not_an_error(key: InstanceKey) -> None:
    assert not auth.csrf_ok("abc", "abcé")
    assert not auth.csrf_ok("é", "abc")
    assert auth.csrf_ok("abc", "abc")
    signer = Signer(b"k", "test")
    good = signer.dumps({"a": 1}, T0)
    with pytest.raises(BadSignature):
        signer.loads(good + "é", T0, 60)
    assert signer.loads(good, T0, 60) == {"a": 1}


# --- a code belongs to the browser that asked for it (0.61.13) -----------------------------------

ME = "uk@indigothread.example"


def _wrong(code: str, n: int = 1) -> str:
    return f"{(int(code) + n) % 1_000_000:06d}"


def _use_up(svc: auth.AuthService, a: uuid.UUID, who: auth.Asker) -> None:
    code = svc.issue_code(ME, "signin", company_id=a, who=who).code
    for i in range(5):
        with pytest.raises(auth.AuthError):
            svc.verify_code(ME, "signin", _wrong(code, i + 1), company_id=a, who=who)


def test_a_strangers_wrong_codes_lock_only_the_strangers_browser(
    svc: auth.AuthService, two_companies: Ids
) -> None:
    a, _ = two_companies
    me, them = auth.Asker("mine", "10.0.0.1"), auth.Asker("theirs", "10.0.0.2")
    mine = svc.issue_code(ME, "signin", company_id=a, who=me).code
    _use_up(svc, a, them)
    with pytest.raises(auth.Locked):
        svc.issue_code(ME, "signin", company_id=a, who=them)
    assert svc.shut_until(ME, "signin", a, me) is None
    svc.verify_code(ME, "signin", mine, company_id=a, who=me)


def test_a_code_works_only_in_the_browser_that_asked(
    svc: auth.AuthService, two_companies: Ids
) -> None:
    a, _ = two_companies
    me, them = auth.Asker("mine", "10.0.0.1"), auth.Asker("theirs", "10.0.0.2")
    code = svc.issue_code(ME, "signin", company_id=a, who=me).code
    with pytest.raises(auth.NoCode):
        svc.verify_code(ME, "signin", code, company_id=a, who=them)
    svc.verify_code(ME, "signin", code, company_id=a, who=me)


def test_new_browsers_do_not_mean_new_guesses(
    svc: auth.AuthService, two_companies: Ids, clock: Clock
) -> None:
    """One network gets ten wrong guesses an hour and every network together twenty; the person's
    own browser still gets a code and signs in."""
    a, _ = two_companies
    for i in range(2):
        _use_up(svc, a, auth.Asker(f"b{i}", "10.0.0.2"))
    with pytest.raises(auth.Locked):
        svc.issue_code(ME, "signin", company_id=a, who=auth.Asker("b2", "10.0.0.2"))
    svc.issue_code(ME, "signin", company_id=a, who=auth.Asker("new", "10.0.0.9"))
    for i in range(2):
        _use_up(svc, a, auth.Asker(f"c{i}", "10.0.0.3"))
    with pytest.raises(auth.Locked) as e:
        svc.issue_code(ME, "signin", company_id=a, who=auth.Asker("c2", "10.0.0.4"))
    assert T0 < e.value.until <= T0 + dt.timedelta(hours=1)
    known = auth.Asker("mine", "10.0.0.2", known=True)
    code = svc.issue_code(ME, "signin", company_id=a, who=known).code
    svc.verify_code(ME, "signin", code, company_id=a, who=known)
    clock.tick(minutes=61)
    svc.issue_code(ME, "signin", company_id=a, who=auth.Asker("c2", "10.0.0.4"))


def test_asking_for_codes_from_new_browsers_is_limited(
    svc: auth.AuthService, two_companies: Ids
) -> None:
    a, _ = two_companies
    for i in range(5):
        svc.issue_code(ME, "signin", company_id=a, who=auth.Asker(f"b{i}", "10.0.0.2"))
    late = auth.Asker("b9", "10.0.0.2")
    with pytest.raises(auth.TooManyCodes):
        svc.issue_code(ME, "signin", company_id=a, who=late)
    assert svc.shut_until(ME, "signin", a, late) == T0 + dt.timedelta(hours=1)
    svc.issue_code(ME, "signin", company_id=a, who=auth.Asker("mine", "10.0.0.2", known=True))


def test_a_known_browser_has_a_lock_of_its_own(
    svc: auth.AuthService, two_companies: Ids, clock: Clock
) -> None:
    a, _ = two_companies
    known = auth.Asker("mine", "10.0.0.1", known=True)
    _use_up(svc, a, known)
    with pytest.raises(auth.Locked):
        svc.issue_code(ME, "signin", company_id=a, who=known)
    clock.tick(minutes=16)
    svc.issue_code(ME, "signin", company_id=a, who=known)


@pytest.mark.parametrize("db_url", ["postgres"], indirect=True)
def test_guesses_at_the_same_moment_from_many_browsers_share_the_limit(
    svc: auth.AuthService, two_companies: Ids
) -> None:
    a, _ = two_companies
    who = [auth.Asker(f"b{i}", "10.0.0.2") for i in range(5)]
    codes = [svc.issue_code(ME, "signin", company_id=a, who=w).code for w in who]
    got = _at_once(
        20,
        lambda i: svc.verify_code(
            ME, "signin", _wrong(codes[i % 5], 1 + i), company_id=a, who=who[i % 5]
        ),
    )
    assert sum(isinstance(e, auth.WrongCode) for e in got) == 10
    assert sum(isinstance(e, auth.Locked) for e in got) == 10
