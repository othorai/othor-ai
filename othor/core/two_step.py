# SPDX-License-Identifier: Apache-2.0
"""Two-step sign-in (0.61, docs/plans/two-factor.md). Web-free; the routes call this.

- The code: RFC 6238 (TOTP) with the standard library only: HMAC-SHA1 over the 30-second step,
  6 digits, one step either side accepted, and the last step used remembered so a code works
  once (no replay).
- The key: 20 random bytes, shown once as base32 and as a QR code (segno, inline SVG), stored
  encrypted under the instance key (AEAD, bound to "totp" and the person), never logged.
- Recovery codes: ten, shown once, stored as HMAC-SHA256 under a per-instance subkey, each used
  once.
- Wrong codes: the email code's rules: 5 tries, then a 15-minute lock.

Two-step is per person (app_user); whether a company requires it is the routes' check at sign-in.
Time comes from an injected clock so tests can move it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import quote

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.core.crypto import InstanceKey
from othor.core.models import AppUser, RecoveryCode, utcnow
from othor.core.signing import same_text
from othor.core.tenancy import Repo

STEP = 30
DIGITS = 6
WINDOW = 1
SECRET_BYTES = 20
RECOVERY_CODES = 10
MAX_ATTEMPTS = 5
LOCK_FOR = timedelta(minutes=15)
ISSUER = "Othor AI"
_NO_COMPANY = uuid.UUID(int=0)
# no 0/O or 1/I/L: a code read off paper is typed right
_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"


class WrongCode(Exception):
    def __init__(self, attempts_left: int) -> None:
        super().__init__("wrong code")
        self.attempts_left = attempts_left


class Locked(Exception):
    def __init__(self, until: datetime) -> None:
        super().__init__("locked")
        self.until = until


class NotOn(Exception):
    """No two-step for this person (or set-up not started)."""


# --- the code (RFC 6238) ---------------------------------------------------------------------


def totp(secret: bytes, step: int) -> str:
    """The six-digit code for one 30-second step (RFC 4226 dynamic truncation)."""
    mac = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    n = struct.unpack(">I", mac[off : off + 4])[0] & 0x7FFFFFFF
    return str(n % 10**DIGITS).zfill(DIGITS)


def match(secret: bytes, code: str, now: int, last_step: int | None) -> int | None:
    """The step this code belongs to (one either side of now), or None; a step at or before the
    last one used is refused (a code works once)."""
    code = "".join(c for c in str(code) if c.isdigit())
    if len(code) != DIGITS:
        return None
    here = now // STEP
    found = None
    for step in range(here - WINDOW, here + WINDOW + 1):
        if same_text(totp(secret, step), code):
            found = step
    if found is None or (last_step is not None and found <= last_step):
        return None
    return found


def new_secret() -> bytes:
    return secrets.token_bytes(SECRET_BYTES)


def b32(secret: bytes) -> str:
    return base64.b32encode(secret).decode().rstrip("=")


def key_groups(secret: bytes) -> str:
    """The key as the person types it into an app: groups of four."""
    k = b32(secret)
    return " ".join(k[i : i + 4] for i in range(0, len(k), 4))


def otpauth_uri(secret: bytes, email: str, company: str) -> str:
    """The link an authenticator app reads from the QR code (Key URI format)."""
    label = quote(f"{ISSUER} ({company})", safe="") + ":" + quote(email, safe="")
    return (
        f"otpauth://totp/{label}?secret={b32(secret)}&issuer={quote(ISSUER, safe='')}"
        f"&algorithm=SHA1&digits={DIGITS}&period={STEP}"
    )


def qr_svg(uri: str) -> str:
    """The QR code as inline SVG (segno, pure Python): no image request, no outside service."""
    import io

    import segno

    out = io.BytesIO()
    segno.make(uri, error="m").save(
        out,
        kind="svg",
        scale=5,
        border=2,
        xmldecl=False,
        svgns=True,
        nl=False,
        title="QR code for your authenticator app",
        svgclass="qr",
        lineclass=None,
    )
    return out.getvalue().decode()


def new_recovery_code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(10))
    return raw[:5] + "-" + raw[5:]


def _norm_recovery(code: str) -> str:
    return "".join(c for c in str(code).lower() if c.isalnum())


# --- the service ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Status:
    on: bool
    pending: bool
    on_since: datetime | None
    codes_left: int


class TwoStep:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        key: InstanceKey,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.sf = session_factory
        self.key = key
        self.clock = clock
        self._mac_key = key.subkey(_NO_COMPANY, "recovery-code")

    # the key at rest ----------------------------------------------------------------------
    def _aad(self, user_id: uuid.UUID) -> bytes:
        return b"othor/totp/" + str(user_id).encode()

    def _seal(self, user_id: uuid.UUID, secret: bytes) -> str:
        return base64.b64encode(self.key.encrypt(secret, aad=self._aad(user_id))).decode()

    def _open(self, user: AppUser) -> bytes | None:
        if not user.totp_secret_enc:
            return None
        return self.key.decrypt(base64.b64decode(user.totp_secret_enc), aad=self._aad(user.id))

    def _hash(self, code: str) -> str:
        return hmac.new(self._mac_key, _norm_recovery(code).encode(), hashlib.sha256).hexdigest()

    def _now(self) -> int:
        return int(self.clock().timestamp())

    def _aware(self, t: datetime | None) -> datetime | None:
        if t is None:
            return None
        from datetime import UTC

        return t if t.tzinfo else t.replace(tzinfo=UTC)

    def _user(self, s: Session, user_id: uuid.UUID, *, lock: bool = False) -> AppUser:
        """`lock`: held until the commit, wherever a code is checked, so codes sent at the same
        moment are counted (and used up) one after the other (othor-ai #333)."""
        u = Repo(s).get(AppUser, user_id)
        if u is None:
            raise NotOn()
        if lock:
            s.refresh(u, with_for_update=True)
        return u

    # reading ------------------------------------------------------------------------------
    def status(self, user_id: uuid.UUID) -> Status:
        with self.sf() as s:
            u = self._user(s, user_id)
            left = s.scalar(
                sa.select(sa.func.count())
                .select_from(RecoveryCode)
                .where(RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None))
            )
            on = u.totp_on_at is not None
            return Status(
                on=on,
                pending=not on and bool(u.totp_secret_enc),
                on_since=self._aware(u.totp_on_at),
                codes_left=int(left or 0) if on else 0,
            )

    def is_on(self, user_id: uuid.UUID) -> bool:
        with self.sf() as s:
            u = Repo(s).get(AppUser, user_id)
            return u is not None and u.totp_on_at is not None

    def on_for(self, user_ids: list[uuid.UUID]) -> set[uuid.UUID]:
        """Who of these has two-step on (People's chip)."""
        if not user_ids:
            return set()
        with self.sf() as s:
            return set(
                s.scalars(
                    sa.select(AppUser.id).where(
                        AppUser.id.in_(user_ids), AppUser.totp_on_at.is_not(None)
                    )
                )
            )

    def secret(self, user_id: uuid.UUID) -> bytes | None:
        """The key, for set-up's QR code (shown only while set-up isn't finished) and tests."""
        with self.sf() as s:
            return self._open(self._user(s, user_id))

    # set up -------------------------------------------------------------------------------
    def begin(self, user_id: uuid.UUID) -> bytes:
        """A new key, kept (encrypted) until the first code confirms it; refused when on. Set-up
        started again keeps the key not yet confirmed, so a scanned code stays valid."""
        with self.sf() as s:
            u = self._user(s, user_id)
            if u.totp_on_at is not None:
                raise ValueError("already on")
            kept = self._open(u)
            if kept is not None:
                return kept
            secret = new_secret()
            u.totp_secret_enc = self._seal(u.id, secret)
            u.totp_last_step = None
            s.commit()
            return secret

    def confirm(self, user_id: uuid.UUID, code: str) -> list[str]:
        """The first code from the app turns two-step on; returns the ten recovery codes (shown
        once: only their hashes are kept)."""
        with self.sf() as s:
            u = self._user(s, user_id, lock=True)
            secret = self._open(u)
            if secret is None or u.totp_on_at is not None:
                raise NotOn()
            self._check(s, u, secret, code)
            u.totp_on_at = self.clock()
            codes = self._new_codes(s, u.id)
            s.commit()
            return codes

    def _new_codes(self, s: Session, user_id: uuid.UUID) -> list[str]:
        s.execute(sa.delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
        codes: list[str] = []
        while len(codes) < RECOVERY_CODES:
            c = new_recovery_code()
            if c not in codes:
                codes.append(c)
        now = self.clock()
        s.add_all(
            RecoveryCode(user_id=user_id, code_hash=self._hash(c), created_at=now) for c in codes
        )
        return codes

    # signing in ---------------------------------------------------------------------------
    def _locked(self, u: AppUser) -> None:
        until = self._aware(u.two_step_locked_until)
        if until is not None and until > self.clock():
            raise Locked(until)

    def _wrong(self, s: Session, u: AppUser) -> None:
        if u.two_step_locked_until is not None:  # _locked passed: the old lock is over
            u.two_step_attempts, u.two_step_locked_until = 0, None
        u.two_step_attempts = (u.two_step_attempts or 0) + 1
        left = MAX_ATTEMPTS - u.two_step_attempts
        if left <= 0:
            u.two_step_locked_until = self.clock() + LOCK_FOR
            u.two_step_attempts = 0
            s.commit()
            raise Locked(u.two_step_locked_until)
        s.commit()
        raise WrongCode(left)

    def _check(self, s: Session, u: AppUser, secret: bytes, code: str) -> None:
        self._locked(u)
        step = match(secret, code, self._now(), u.totp_last_step)
        if step is None:
            self._wrong(s, u)
        u.totp_last_step = step
        u.two_step_attempts, u.two_step_locked_until = 0, None

    def check(self, user_id: uuid.UUID, code: str) -> None:
        """A code from the app at sign-in (or before turning off); WrongCode / Locked."""
        with self.sf() as s:
            u = self._user(s, user_id, lock=True)
            secret = self._open(u)
            if secret is None or u.totp_on_at is None:
                raise NotOn()
            self._check(s, u, secret, code)
            s.commit()

    def use_recovery(self, user_id: uuid.UUID, code: str) -> int:
        """A recovery code instead of the app's: used up; returns how many are left."""
        with self.sf() as s:
            u = self._user(s, user_id, lock=True)
            if u.totp_on_at is None:
                raise NotOn()
            self._locked(u)
            h = self._hash(code)
            row = None
            for r in s.scalars(
                sa.select(RecoveryCode).where(
                    RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None)
                )
            ):
                if hmac.compare_digest(r.code_hash, h):
                    row = r
            if row is None:
                self._wrong(s, u)
            assert row is not None
            row.used_at = self.clock()
            u.two_step_attempts, u.two_step_locked_until = 0, None
            s.flush()
            left = s.scalar(
                sa.select(sa.func.count())
                .select_from(RecoveryCode)
                .where(RecoveryCode.user_id == user_id, RecoveryCode.used_at.is_(None))
            )
            s.commit()
            return int(left or 0)

    def new_codes(self, user_id: uuid.UUID, code: str) -> list[str]:
        """Ten new recovery codes after a fresh code from the app (the old ones stop working)."""
        with self.sf() as s:
            u = self._user(s, user_id, lock=True)
            secret = self._open(u)
            if secret is None or u.totp_on_at is None:
                raise NotOn()
            self._check(s, u, secret, code)
            codes = self._new_codes(s, u.id)
            s.commit()
            return codes

    # off ----------------------------------------------------------------------------------
    def _clear(self, s: Session, u: AppUser) -> None:
        u.totp_secret_enc = None
        u.totp_on_at = None
        u.totp_last_step = None
        u.two_step_attempts, u.two_step_locked_until = 0, None
        s.execute(sa.delete(RecoveryCode).where(RecoveryCode.user_id == u.id))

    def turn_off(self, user_id: uuid.UUID, code: str) -> None:
        """Off, after a fresh code from the app (the route refuses it while a company requires
        two-step)."""
        with self.sf() as s:
            u = self._user(s, user_id, lock=True)
            secret = self._open(u)
            if secret is None or u.totp_on_at is None:
                raise NotOn()
            self._check(s, u, secret, code)
            self._clear(s, u)
            s.commit()

    def cancel(self, user_id: uuid.UUID) -> None:
        """Set-up stopped before the first code: the key not yet confirmed goes."""
        with self.sf() as s:
            u = self._user(s, user_id)
            if u.totp_on_at is None:
                self._clear(s, u)
                s.commit()

    def reset(self, user_id: uuid.UUID) -> bool:
        """An admin's reset (a lost phone): the key and codes go; the person sets it up again
        (at once, where the company requires it). Returns whether it was on."""
        with self.sf() as s:
            u = self._user(s, user_id)
            was = u.totp_on_at is not None
            self._clear(s, u)
            s.commit()
            return was
