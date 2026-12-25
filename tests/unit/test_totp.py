# SPDX-License-Identifier: Apache-2.0
"""Two-step sign-in (0.61, docs/plans/two-factor.md): the authenticator code (RFC 6238), the
recovery codes and the lock, in othor.core.two_step. Written before the code."""

import datetime as dt
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.core import two_step
from othor.core.crypto import InstanceKey
from othor.core.models import AppUser, RecoveryCode

T0 = dt.datetime(2026, 12, 18, 9, 0, tzinfo=dt.UTC)
RFC_SECRET = b"12345678901234567890"


# --- RFC 6238 appendix B (SHA-1), the last six digits of each eight-digit value ----------------


@pytest.mark.parametrize(
    ("t", "code"),
    [
        (59, "287082"),
        (1111111109, "081804"),
        (1111111111, "050471"),
        (1234567890, "005924"),
        (2000000000, "279037"),
        (20000000000, "353130"),
    ],
)
def test_rfc_6238_vectors(t: int, code: str) -> None:
    assert two_step.totp(RFC_SECRET, t // two_step.STEP) == code


def test_one_step_either_side_is_accepted_and_two_are_not() -> None:
    now = 1234567890
    step = now // two_step.STEP
    for d in (-1, 0, 1):
        assert (
            two_step.match(RFC_SECRET, two_step.totp(RFC_SECRET, step + d), now, None) == step + d
        )
    for d in (-2, 2):
        assert two_step.match(RFC_SECRET, two_step.totp(RFC_SECRET, step + d), now, None) is None


def test_a_used_step_is_refused() -> None:
    now = 1234567890
    step = now // two_step.STEP
    code = two_step.totp(RFC_SECRET, step)
    assert two_step.match(RFC_SECRET, code, now, step) is None
    assert two_step.match(RFC_SECRET, code, now, step - 1) == step


def test_the_key_and_the_app_link() -> None:
    key = two_step.b32(RFC_SECRET)
    assert key == "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # gitleaks:allow (RFC 6238 test key)
    uri = two_step.otpauth_uri(RFC_SECRET, "uk@indigothread.example", "Indigo Thread Co.")
    assert uri.startswith("otpauth://totp/Othor%20AI%20%28Indigo%20Thread%20Co.%29:uk%40")
    assert "secret=" + key in uri and "issuer=Othor%20AI" in uri
    svg = two_step.qr_svg(uri)
    assert svg.startswith("<svg") and "<script" not in svg


# --- the service: set up, sign in, recovery codes, lock, off, reset ----------------------------


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> dt.datetime:
        return self.t


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def svc(session_factory: sessionmaker[Session], tmp_path: Path, clock: Clock) -> two_step.TwoStep:
    key = InstanceKey.load_or_create(tmp_path / "k", allow_create=True)
    return two_step.TwoStep(session_factory, key, clock=clock)


@pytest.fixture
def user(session_factory: sessionmaker[Session]) -> uuid.UUID:
    with session_factory() as s:
        u = AppUser(email="uk@indigothread.example", name="Unni")
        s.add(u)
        s.commit()
        return u.id


def _now_code(svc: two_step.TwoStep, user: uuid.UUID, clock: Clock, ahead: int = 0) -> str:
    secret = svc.secret(user)
    assert secret is not None
    return two_step.totp(secret, int(clock().timestamp()) // two_step.STEP + ahead)


def test_set_up_needs_the_right_code_and_gives_ten_codes_once(
    svc: two_step.TwoStep, user: uuid.UUID, clock: Clock, session_factory: sessionmaker[Session]
) -> None:
    assert not svc.status(user).on
    svc.begin(user)
    assert svc.status(user).pending and not svc.status(user).on
    with pytest.raises(two_step.WrongCode):
        svc.confirm(user, "000000" if _now_code(svc, user, clock) != "000000" else "111111")
    codes = svc.confirm(user, _now_code(svc, user, clock))
    assert len(codes) == two_step.RECOVERY_CODES and len(set(codes)) == len(codes)
    st = svc.status(user)
    assert st.on and st.codes_left == 10 and st.on_since == T0
    with session_factory() as s:
        u = s.get(AppUser, user)
        assert (
            u is not None
            and u.totp_secret_enc
            and two_step.b32(svc.secret(user) or b"") not in str(u.totp_secret_enc)
        )
        stored = s.scalars(sa.select(RecoveryCode.code_hash)).all()
    assert not set(codes) & set(stored)  # only hashes are kept


def test_sign_in_code_works_once_per_step(
    svc: two_step.TwoStep, user: uuid.UUID, clock: Clock
) -> None:
    svc.begin(user)
    svc.confirm(user, _now_code(svc, user, clock))
    clock.t += dt.timedelta(seconds=60)
    code = _now_code(svc, user, clock)
    svc.check(user, code)
    with pytest.raises(two_step.WrongCode):
        svc.check(user, code)  # the same code again, inside its window


def test_five_wrong_codes_lock_for_fifteen_minutes(
    svc: two_step.TwoStep, user: uuid.UUID, clock: Clock
) -> None:
    svc.begin(user)
    svc.confirm(user, _now_code(svc, user, clock))
    clock.t += dt.timedelta(seconds=60)
    right = _now_code(svc, user, clock)
    wrong = "000000" if right != "000000" else "111111"
    for left in (4, 3, 2, 1):
        with pytest.raises(two_step.WrongCode) as e:
            svc.check(user, wrong)
        assert e.value.attempts_left == left
    with pytest.raises(two_step.Locked):
        svc.check(user, wrong)
    with pytest.raises(two_step.Locked):
        svc.check(user, right)  # locked: even the right code waits
    clock.t += dt.timedelta(minutes=15, seconds=1)
    svc.check(user, _now_code(svc, user, clock))


def test_a_recovery_code_works_once(svc: two_step.TwoStep, user: uuid.UUID, clock: Clock) -> None:
    svc.begin(user)
    codes = svc.confirm(user, _now_code(svc, user, clock))
    assert svc.use_recovery(user, codes[0].upper().replace("-", " ")) == 9
    with pytest.raises(two_step.WrongCode):
        svc.use_recovery(user, codes[0])


def test_turn_off_needs_a_fresh_code_and_reset_clears_everything(
    svc: two_step.TwoStep, user: uuid.UUID, clock: Clock, session_factory: sessionmaker[Session]
) -> None:
    svc.begin(user)
    svc.confirm(user, _now_code(svc, user, clock))
    clock.t += dt.timedelta(seconds=60)
    with pytest.raises(two_step.WrongCode):
        svc.turn_off(user, "12345")
    svc.turn_off(user, _now_code(svc, user, clock))
    assert not svc.status(user).on and svc.secret(user) is None
    svc.begin(user)
    svc.confirm(user, _now_code(svc, user, clock, ahead=1))
    svc.reset(user)
    assert not svc.status(user).on and svc.status(user).codes_left == 0
    with session_factory() as s:
        assert s.scalar(sa.select(sa.func.count()).select_from(RecoveryCode)) == 0


# --- codes sent at the same moment (othor-ai #333) ---------------------------------------------


def _at_once(n: int, call: Callable[[int], object]) -> list[object]:
    gate = threading.Barrier(n)

    def one(i: int) -> object:
        gate.wait(timeout=20)
        try:
            return call(i)
        except (two_step.WrongCode, two_step.Locked) as e:
            return e

    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(one, range(n)))


@pytest.mark.parametrize("db_url", ["postgres"], indirect=True)
def test_wrong_codes_at_the_same_moment_share_one_limit(
    svc: two_step.TwoStep, user: uuid.UUID, clock: Clock
) -> None:
    svc.begin(user)
    svc.confirm(user, _now_code(svc, user, clock))
    clock.t += dt.timedelta(seconds=90)
    real = {_now_code(svc, user, clock, d) for d in (-1, 0, 1)}
    bad = [c for c in (f"{i:06d}" for i in range(20)) if c not in real][:12]
    got = _at_once(12, lambda i: svc.check(user, bad[i]))
    assert sorted(e.attempts_left for e in got if isinstance(e, two_step.WrongCode)) == [1, 2, 3, 4]
    assert sum(isinstance(e, two_step.Locked) for e in got) == 8


@pytest.mark.parametrize("db_url", ["postgres"], indirect=True)
def test_one_recovery_code_at_the_same_moment_works_once(
    svc: two_step.TwoStep, user: uuid.UUID, clock: Clock
) -> None:
    svc.begin(user)
    codes = svc.confirm(user, _now_code(svc, user, clock))
    got = _at_once(4, lambda i: svc.use_recovery(user, codes[0]))
    assert got.count(9) == 1 and sum(isinstance(e, two_step.WrongCode) for e in got) == 3


def test_digits_of_another_script_are_wrong_not_an_error() -> None:
    assert two_step.match(RFC_SECRET, "١٢٣٤٥٦", 1234567890, None) is None
