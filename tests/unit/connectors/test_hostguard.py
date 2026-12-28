# SPDX-License-Identifier: Apache-2.0
"""The source-host guard (owner, 16 Nov 2026; othor.ai only): a sample service name or any host
that resolves to a non-public address is refused, at save and on every connection, and the
connection goes to the address that was checked. Off by default; allowed companies skip it."""

from __future__ import annotations

import socket
import threading
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors.sql import hostguard
from othor.connectors.sql.engine import SqlCreds, friendly_error, make_engine

PUBLIC = "93.184.216.34"


def _resolves(monkeypatch: pytest.MonkeyPatch, *addrs: str) -> None:
    def fake(host: str, port: Any, *a: Any, **kw: Any) -> list[Any]:
        if not addrs:
            raise socket.gaierror("no such name")
        out = []
        for x in addrs:
            fam = socket.AF_INET6 if ":" in x else socket.AF_INET
            out.append((fam, socket.SOCK_STREAM, 6, "", (x, port)))
        return out

    monkeypatch.setattr(hostguard.socket, "getaddrinfo", fake)


@pytest.fixture(autouse=True)
def _off_after() -> Any:
    yield
    hostguard.configure(SimpleNamespace())


def _on(allow: str = "") -> None:
    hostguard.configure(SimpleNamespace(source_host_guard=True, source_host_allow=allow))


@pytest.mark.parametrize("host", ["sales-dw", "erp-db", "ERP-DB", "erp-db."])
def test_sample_names_are_refused(host: str) -> None:
    assert hostguard.refusal(host, 5432) == ("sample", [])


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "db",
        "127.0.0.1",
        "10.0.3.7",
        "172.16.0.5",
        "192.168.1.10",
        "169.254.169.254",  # the cloud metadata address
        "100.64.0.1",  # shared (CGNAT)
        "0.0.0.0",  # noqa: S104 (an address we refuse, not one we bind)
        "::1",
        "fd00::1",
        "::ffff:10.0.0.1",
        "[::1]",
        "224.0.0.1",
    ],
)
def test_internal_addresses_are_refused(host: str) -> None:
    assert hostguard.refusal(host, 5432)[0] == "private"


def test_a_public_address_passes_and_is_returned() -> None:
    assert hostguard.refusal(PUBLIC, 5432) == (None, [PUBLIC])


def test_a_name_is_refused_if_any_address_is_private(monkeypatch: pytest.MonkeyPatch) -> None:
    _resolves(monkeypatch, PUBLIC, "10.0.0.8")
    assert hostguard.refusal("db.example.com", 5432)[0] == "private"
    _resolves(monkeypatch, PUBLIC)
    assert hostguard.refusal("db.example.com", 5432) == (None, [PUBLIC])


def test_a_name_that_does_not_resolve_is_not_tried(monkeypatch: pytest.MonkeyPatch) -> None:
    _resolves(monkeypatch)
    assert hostguard.refusal("nowhere.example.com", 5432) == (None, [])
    with pytest.raises(hostguard.Unresolved):
        hostguard.check("nowhere.example.com", 5432)


def test_off_by_default_and_the_allow_list_skips_it() -> None:
    hostguard.configure(SimpleNamespace())
    assert not hostguard.applies(slug="anyone")
    _on("indigo, indigo2,test")
    assert hostguard.applies(slug="trialco")
    assert not hostguard.applies(slug="indigo2") and not hostguard.applies(slug="INDIGO")
    assert hostguard.applies()  # an unknown company: guarded


def _creds(host: str, dialect: str = "postgresql", ssl: str = "require") -> SqlCreds:
    return SqlCreds(
        dialect,  # type: ignore[arg-type]
        host,
        5432 if dialect == "postgresql" else 3306,
        "erp",
        "reader",
        "pw",
        ssl,  # type: ignore[arg-type]
        company_id=uuid.uuid4(),
    )


class _Caught(Exception):
    pass


def _cparams(eng: sa.Engine) -> dict[str, Any]:
    """The parameters the driver would get, after the guard's listener ran (no server)."""
    got: dict[str, Any] = {}

    def _grab(*_a: Any, **cparams: Any) -> None:
        got.update(cparams)
        raise _Caught

    eng.dialect.connect = _grab  # type: ignore[method-assign]
    with pytest.raises(_Caught):
        eng.connect()
    return got


def test_every_connection_checks_again_and_pins_the_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _on()
    _resolves(monkeypatch, PUBLIC)
    p = _cparams(make_engine(_creds("db.example.com")))
    assert p["host"] == "db.example.com" and p["hostaddr"] == PUBLIC  # TLS keeps the name
    m = _cparams(make_engine(_creds("db.example.com", "mysql")))
    assert m["host"] == "db.example.com"  # its look-ups are checked instead (below)


@pytest.mark.parametrize("ssl", ["require", "verify-ca"])
@pytest.mark.parametrize("dialect", ["mysql", "mssql", "oracle"])
def test_a_name_that_moves_inside_after_the_check_is_never_connected_to(
    monkeypatch: pytest.MonkeyPatch, dialect: str, ssl: str
) -> None:
    """The real driver looks the name up again: the first answer was public, the second is not."""
    answers = [PUBLIC]
    opened: list[Any] = []
    real = socket.socket.connect

    def lookup(host: str, port: Any, *_a: Any, **_k: Any) -> list[Any]:
        addr = answers.pop(0) if answers else "127.0.0.1"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, int(port or 0)))]

    def connect(self: socket.socket, to: Any) -> None:
        opened.append(to)
        real(self, to)

    _on()
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket.socket, "connect", connect)
    c = _creds("db.example.com", dialect, ssl=ssl)
    with pytest.raises(hostguard.PrivateHost) as e:
        make_engine(c).connect()
    assert opened == []
    assert friendly_error(e.value, c) == hostguard.MESSAGE


def test_look_ups_outside_a_guarded_connection_are_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _on()
    _resolves(monkeypatch, PUBLIC)
    _cparams(make_engine(_creds("db.example.com", "mysql")))
    _resolves(monkeypatch, "10.0.0.8")
    assert socket.getaddrinfo("erp-db", 5432)[0][4][0] == "10.0.0.8"


def test_a_dns_change_after_saving_is_refused_at_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    _on()
    c = _creds("db.example.com")
    eng = make_engine(c)
    _resolves(monkeypatch, "10.1.2.3")  # the name now points inside
    with pytest.raises(hostguard.PrivateHost) as e:
        eng.connect()
    assert friendly_error(e.value, c) == hostguard.MESSAGE
    assert "10.1.2.3" not in friendly_error(e.value, c)


def test_the_sample_host_is_refused_at_connect_with_the_plain_line() -> None:
    _on()
    c = _creds("erp-db", "mysql")
    with pytest.raises(hostguard.PrivateHost) as e:
        make_engine(c).connect()
    assert friendly_error(e.value, c) == (
        "This address is on a private network. "
        "Othor AI connects only to databases reachable from the internet."
    )


def test_off_the_engine_has_no_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    hostguard.configure(SimpleNamespace())
    p = _cparams(make_engine(_creds("sales-dw")))
    assert p["host"] == "sales-dw" and "hostaddr" not in p


# A visitor's copy of a sample company (the sample sign-up, owner 13 Dec 2026): the sample
# containers as the read-only role only; the visitor owns the copy and could edit its sources


def _copies(monkeypatch: pytest.MonkeyPatch, origin: str | None) -> uuid.UUID:
    cid = uuid.uuid4()
    monkeypatch.setitem(hostguard._policy.origins, cid, origin)
    return cid


@pytest.mark.parametrize("host", ["sales-dw", "erp-db", "SALES-DW."])
def test_a_sample_copy_reaches_the_sample_containers_as_the_read_only_role(
    monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    _on()
    cid = _copies(monkeypatch, "sample")
    assert hostguard.sample_copy(host, "othor_ro", company_id=cid)
    c = SqlCreds(
        **{**_creds(host.lower().rstrip(".")).__dict__, "user": "othor_ro", "company_id": cid}
    )
    p = _cparams(make_engine(c))  # no guard on the engine: the service name is used as it is
    assert p["host"] == host.lower().rstrip(".") and "hostaddr" not in p


@pytest.mark.parametrize(
    ("host", "user", "origin"),
    [
        ("sales-dw", "dw_admin", "sample"),  # another login to the sample containers
        ("erp-db", "root", "sample"),
        ("sales-dw", "othor_ro", None),  # a company of their own, not a sample copy
        ("sales-dw", "othor_ro", "signup"),
        ("10.0.0.5", "othor_ro", "sample"),  # any other private host
        ("localhost", "othor_ro", "sample"),
        ("db", "othor_ro", "sample"),
    ],
)
def test_anything_else_from_a_sample_copy_is_still_refused(
    monkeypatch: pytest.MonkeyPatch, host: str, user: str, origin: str | None
) -> None:
    _on()
    cid = _copies(monkeypatch, origin)
    assert not hostguard.sample_copy(host, user, company_id=cid)
    c = SqlCreds(**{**_creds(host).__dict__, "user": user, "company_id": cid})
    with pytest.raises(hostguard.PrivateHost):
        make_engine(c).connect()


def test_first_connections_at_the_same_moment_install_the_check_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """othor-ai #400: a second thread must not take the check itself for the real look-up."""
    real = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 3306))]

    def lookup(*_: Any, **__: Any) -> Any:
        return real

    first_in, second_done = threading.Event(), threading.Event()
    reads: list[str] = []

    class Paused:
        """The module's `socket`; it holds the first thread between its look and its change."""

        def __getattr__(self, name: str) -> Any:
            if name == "getaddrinfo" and threading.current_thread().name == "first":
                reads.append(name)
                if len(reads) == 2:  # it has looked, and is about to take the real look-up
                    first_in.set()
                    second_done.wait(0.3)
            return getattr(socket, name)

        def __setattr__(self, name: str, value: Any) -> None:
            setattr(socket, name, value)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(hostguard, "_lookup", lookup)
    monkeypatch.setattr(hostguard, "socket", Paused())

    def second() -> None:
        first_in.wait(2)
        hostguard._install()
        second_done.set()

    threads = [
        threading.Thread(target=hostguard._install, name="first"),
        threading.Thread(target=second, name="second"),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert hostguard._lookup is lookup
    assert socket.getaddrinfo("db.example.com", 3306) == real
