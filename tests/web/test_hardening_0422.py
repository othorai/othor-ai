# SPDX-License-Identifier: Apache-2.0
"""Release 0.42.2 hardening (28 Nov 2026): the mail provider refusing an address is said in place
(#192), and the VAPT's Low findings: CSV formulas (L1), zip sizes that lie (L3), IPv4 inside IPv6
(L4), headers (X3, X5), /healthz (L6), renders per company (L8), the consent page (I2)."""

from __future__ import annotations

import io
import zipfile

import pytest

from othor.connectors.sql import hostguard
from othor.core import csvsafe
from othor.setup import filecheck
from othor.setup.uploads import UploadRefused
from othor.web.middleware import security_headers
from tests.web.conftest import ROOT, Env, signup

UNSENT = "We couldn’t send a code to that address. Check it, or use another."


def test_signup_to_a_refused_address_says_so_in_place(env: Env) -> None:
    env.relay.refuse.add("gone@nowhere.example")
    tok = env.csrf(f"{ROOT}/signup")
    r = env.client.post(
        f"{ROOT}/signup",
        data={"csrf": tok, "name": "A B", "email": "gone@nowhere.example", "company": "Gone Co"},
        follow_redirects=False,
    )
    assert r.status_code == 400
    assert UNSENT in r.text and "Traceback" not in r.text


def test_signin_to_a_refused_address_says_so_in_place(env: Env) -> None:
    signup(env)
    host = env.host("indigothread")
    env.relay.refuse.add("uk@indigothread.example")
    tok = env.csrf(f"{host}/login")
    r = env.client.post(
        f"{host}/login",
        data={"csrf": tok, "email": "uk@indigothread.example"},
        follow_redirects=False,
    )
    assert r.status_code == 400 and UNSENT in r.text
    assert "auth.code_not_sent" in [e.action for e in env.events()]


def test_csv_cells_never_start_a_formula() -> None:
    assert csvsafe.cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert csvsafe.cell("+cmd") == "'+cmd"
    assert csvsafe.cell("@SUM(1)") == "'@SUM(1)"
    assert csvsafe.cell("\tx") == "'\tx"
    assert csvsafe.cell("\n=1+1") == "'\n=1+1"  # a line feed is a formula trigger too
    assert csvsafe.cell(" =1+1") == "' =1+1"  # leading spaces don't hide the trigger
    assert csvsafe.cell("  +cmd") == "'  +cmd"
    for full_width in ("＝1+1", "＋cmd", "－cmd", "＠SUM(1)"):  # full-width forms, some locales
        assert csvsafe.cell(full_width) == "'" + full_width
    assert csvsafe.cell("-5.7") == "-5.7" and csvsafe.cell("+3") == "+3"  # numbers stay numbers
    assert csvsafe.cell(" -5.7") == " -5.7" and csvsafe.cell(" +3") == " +3"
    assert csvsafe.cell("Surat") == "Surat" and csvsafe.cell(None) == ""
    text = csvsafe.rows(["a", "b"], [["=1+1", "x,y"]])
    assert text == 'a,b\n\'=1+1,"x,y"\n'


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_a_docx_is_measured_by_what_it_unpacks_to(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"a" * 50_000})
    filecheck._zip(doc, "docx")  # within the cap
    # what it really unpacks to is counted chunk by chunk, whatever the zip declares
    monkeypatch.setattr(filecheck, "CHUNK", 1024)
    monkeypatch.setattr(filecheck, "MAX_UNZIPPED", 40_000)
    with pytest.raises(UploadRefused, match="too large"):
        filecheck._unzipped_size(doc)


def test_ipv4_inside_ipv6_is_checked() -> None:
    for internal in (
        "64:ff9b::a9fe:a9fe",  # NAT64 of 169.254.169.254
        "2002:a9fe:a9fe::1",  # 6to4
        "::ffff:169.254.169.254",  # IPv4-mapped
        "::a9fe:a9fe",  # IPv4-compatible
        "::1",
    ):
        assert not hostguard._public(internal), internal
    assert hostguard._public("2001:4860:4860::8888") and hostguard._public("8.8.8.8")


def test_headers_and_where_forms_may_go() -> None:
    page = dict(security_headers("/home", "prod", "othor.ai"))
    csp = page[b"content-security-policy"].decode()
    assert "form-action 'self' https://accounts.google.com othor.ai:* *.othor.ai:*" in csp
    assert " https: " not in csp + " "
    assert b"camera=()" in page[b"permissions-policy"]
    assert page[b"cross-origin-opener-policy"] == b"same-origin"
    assert page[b"x-permitted-cross-domain-policies"] == b"none"
    consent = dict(security_headers("/oauth/authorize", "prod", "othor.ai"))
    assert "form-action 'self' https:" in consent[b"content-security-policy"].decode()
    picker = dict(security_headers("/sources", "prod", "othor.ai"))
    assert picker[b"cross-origin-opener-policy"] == b"same-origin-allow-popups"


def test_healthz_says_only_status_and_release(env: Env) -> None:
    body = env.client.get(f"{ROOT}/healthz").json()
    assert set(body) == {"status", "version"} and body["status"] == "ok"


def test_renders_are_limited_per_company(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    from othor.core import ratelimit as rl

    signup(env)
    host = env.host("indigothread")
    monkeypatch.setattr(rl, "RENDERS", rl.Limit("renders", 2, rl.RENDERS.window))
    codes = [env.client.get(f"{host}/audit.csv").status_code for _ in range(3)]
    assert codes[:2] != [429, 429] and codes[2] == 429


def test_the_consent_refusal_escapes_the_company_name() -> None:
    pytest.importorskip("othor_ee", reason="The consent page is part of the enterprise edition")
    from othor_ee.mcp.oauth import _admins_only

    class Co:
        name = "<b>Evil</b> Co"

    assert "&lt;b&gt;Evil&lt;/b&gt;" in _admins_only(Co())
