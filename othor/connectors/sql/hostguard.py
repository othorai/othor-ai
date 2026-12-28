# SPDX-License-Identifier: Apache-2.0
"""The source-host guard (owner, 16 Nov 2026; othor.ai only): with sign-up open, a stranger's
PostgreSQL or MySQL source may not point at our own network. A host that is a sample service name
(`sales-dw`, `erp-db`), a name with no dot, or resolves to any address that isn't public
(private, loopback, link-local and the cloud metadata address, shared CGNAT, multicast, reserved,
IPv6 unique-local or mapped) is refused, at save and again on every connection; the connection
then goes to the address that was checked, so a DNS change between check and connect can't slip
past. Off unless OTHOR_SOURCE_HOST_GUARD is set (self-hosters connect to their own private
databases); OTHOR_SOURCE_HOST_ALLOW names companies (slugs) it skips, the sample company's while
it lives. A visitor's copy of a sample company (company.origin "sample", the sample sign-up) may
reach the sample service names only, and only as the read-only role `othor_ro` (owner, 13 Dec
2026): the visitor owns the copy and could edit its sources, so any other host, or any other
login to the sample containers, stays refused. Never logs or stores the host or an address."""

from __future__ import annotations

import contextvars
import ipaddress
import socket
import threading
import uuid
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import sqlalchemy as sa

MESSAGE = (
    "This address is on a private network. "
    "Othor AI connects only to databases reachable from the internet."
)
SAMPLE_NAMES = frozenset({"sales-dw", "erp-db"})
SAMPLE_ROLE = "othor_ro"  # the sample containers' read-only role (grants on invented data only)
SAMPLE_ORIGIN = "sample"  # company.origin of a visitor's copy of a sample company


class PrivateHost(Exception):
    """The host is refused (MESSAGE); `kind` is "sample" or "private"."""

    def __init__(self, kind: str) -> None:
        super().__init__(MESSAGE)
        self.kind = kind


class Unresolved(Exception):
    """The host has no address right now: the connection isn't tried (the owner sees "Can't
    reach"), so nothing ever connects to an address that wasn't checked."""


class _Policy:
    def __init__(self) -> None:
        self.on = False
        self.allow: frozenset[str] = frozenset()
        self.sf: Any = None
        self.slugs: dict[uuid.UUID, str] = {}
        self.origins: dict[uuid.UUID, str | None] = {}


_policy = _Policy()


def configure(settings: Any, sf: Any = None) -> None:
    """From the settings, once per app or worker (create_app, WorkerContext, EngineContext)."""
    _policy.on = bool(getattr(settings, "source_host_guard", False))
    raw = getattr(settings, "source_host_allow", "") or ""
    _policy.allow = frozenset(x.strip().lower() for x in raw.split(",") if x.strip())
    if sf is not None:
        _policy.sf = sf
    _policy.slugs = {}
    _policy.origins = {}


def _slug(company_id: uuid.UUID) -> str | None:
    if company_id in _policy.slugs:
        return _policy.slugs[company_id]
    if _policy.sf is None:
        return None
    import sqlalchemy as sa

    from othor.core.models import Company
    from othor.core.tenancy import system_scope

    with _policy.sf() as s, system_scope("source-host guard"):
        slug: str | None = s.scalar(sa.select(Company.slug).where(Company.id == company_id))
    if slug is not None:
        _policy.slugs[company_id] = slug
    return slug


def _origin(company_id: uuid.UUID | None, slug: str | None) -> str | None:
    if company_id is not None and company_id in _policy.origins:
        return _policy.origins[company_id]
    if _policy.sf is None or (company_id is None and slug is None):
        return None
    import sqlalchemy as sa

    from othor.core.models import Company
    from othor.core.tenancy import system_scope

    q = sa.select(Company.id, Company.origin)
    if company_id is not None:
        q = q.where(Company.id == company_id)
    else:
        q = q.where(Company.slug == slug)
    with _policy.sf() as s, system_scope("source-host guard"):
        row = s.execute(q).first()
    if row is None:
        return None
    origin: str | None = row[1]
    _policy.origins[row[0]] = origin
    return origin


def sample_copy(
    host: str,
    user: str | None,
    company_id: uuid.UUID | None = None,
    slug: str | None = None,
) -> bool:
    """A visitor's copy of a sample company reading the sample containers as the read-only role:
    the one private reach the guard lets through. Anything else: False."""
    name = (host or "").strip().rstrip(".").lower()
    if name not in SAMPLE_NAMES or (user or "") != SAMPLE_ROLE:
        return False
    return _origin(company_id, slug) == SAMPLE_ORIGIN


def applies(company_id: uuid.UUID | None = None, slug: str | None = None) -> bool:
    """The guard is on and this company isn't on the allow-list. An unknown company: on."""
    if not _policy.on:
        return False
    if slug is None and company_id is not None:
        slug = _slug(company_id)
    return (slug or "").lower() not in _policy.allow


# IPv6 forms that carry an IPv4 address inside them (VAPT L4, 28 Nov 2026): NAT64 (well-known and
# local-use prefixes) and the old IPv4-compatible form; 6to4 and Teredo are read by `ipaddress`
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))
_COMPAT = ipaddress.ip_network("::/96")


def _embedded(ip: ipaddress.IPv6Address) -> list[ipaddress.IPv4Address]:
    out: list[ipaddress.IPv4Address] = []
    if ip.ipv4_mapped is not None:
        out.append(ip.ipv4_mapped)
    if ip.sixtofour is not None:
        out.append(ip.sixtofour)
    if ip.teredo is not None:
        out.extend(ip.teredo)
    if any(ip in n for n in _NAT64) or (ip in _COMPAT and int(ip) > 1):
        out.append(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return out


def _public(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        inner = _embedded(ip)
        if inner:  # every IPv4 address it carries must be public, and so must the wrapper's own
            return all(v.is_global and not v.is_multicast for v in inner) and not any(
                ip in n for n in _NAT64
            )
    return ip.is_global and not ip.is_multicast


def refusal(host: str, port: int) -> tuple[str | None, list[str]]:
    """(why it's refused: "sample" or "private", or None; the checked addresses to connect to).
    A name that doesn't resolve: (None, [])."""
    name = host.strip().rstrip(".").lower()
    if name in SAMPLE_NAMES:
        return "sample", []
    try:
        literal = ipaddress.ip_address(name.strip("[]"))
    except ValueError:
        literal = None
    if literal is None and "." not in name:
        return "private", []  # localhost, a container or service name: never on the internet
    try:
        infos = socket.getaddrinfo(name.strip("[]"), port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return None, []
    addrs = list(dict.fromkeys(str(i[4][0]) for i in infos))
    if not addrs or not all(_public(a) for a in addrs):
        return ("private", []) if addrs else (None, [])
    return None, addrs


def check(host: str, port: int) -> str:
    """For a connection about to be made: the address to connect to, or raise."""
    why, addrs = refusal(host, port)
    if why:
        raise PrivateHost(why)
    if not addrs:
        raise Unresolved(host)
    return addrs[0]


# --- drivers that look the name up themselves ---------------------------------------------------
# PyMySQL, pytds and oracledb take no "connect here, but check the certificate for that name", and
# a SQL Server or an Oracle listener may answer "go to that other host". So the name stays, and
# while such a connection is being made every look-up in this thread goes through the check: the
# driver only ever gets addresses that passed, with no second look-up in between.

_watching: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "othor_hostguard", default=None
)
_lookup = socket.getaddrinfo
_install_lock = threading.Lock()


def _checked_getaddrinfo(host: Any, port: Any, *args: Any, **kw: Any) -> Any:
    infos = _lookup(host, port, *args, **kw)
    refused = _watching.get()
    if refused is not None and not (infos and all(_public(str(i[4][0])) for i in infos)):
        refused.append("private")
        raise socket.gaierror(socket.EAI_NONAME, "refused")
    return infos


def watch(eng: sa.Engine, host: str, port: int) -> None:
    """Every connection of this engine: the host checked, then made with its look-ups checked."""
    import sqlalchemy as sa

    @sa.event.listens_for(eng, "do_connect")
    def _guard(dialect: Any, _rec: Any, cargs: Any, cparams: dict[str, Any]) -> Any:
        check(host, port)
        _install()
        refused: list[str] = []
        token = _watching.set(refused)
        try:
            return dialect.connect(*cargs, **cparams)
        except Exception as e:
            if refused:
                raise PrivateHost(refused[0]) from e
            raise
        finally:
            _watching.reset(token)


def _install() -> None:
    """Put the check in front of the look-up, once; it does nothing outside `watch`.

    Under a lock (othor-ai #400): two first connections at the same moment could otherwise take the
    check itself for the real look-up, and every look-up after that would call itself.
    """
    global _lookup
    with _install_lock:
        if socket.getaddrinfo is not _checked_getaddrinfo:
            _lookup = socket.getaddrinfo
            socket.getaddrinfo = _checked_getaddrinfo
