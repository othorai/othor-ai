# SPDX-License-Identifier: Apache-2.0
"""0.61.17: a form's token belongs to its own host. Outside dev and test its cookie carries the
prefix browsers keep to one host, as the session's does, and a post that says it comes from
another host is refused."""

from __future__ import annotations

import re

import pytest

from tests.web.conftest import ROOT, Env, signup


@pytest.fixture
def live(env: Env) -> Env:
    signup(env)
    return env


def _post(env: Env, **headers: str) -> int:
    h = env.host("indigothread")
    tok = env.csrf(h + "/settings")
    r = env.client.post(
        h + "/settings/tab-icon", data={"csrf": tok}, headers={"HX-Request": "true", **headers}
    )
    return r.status_code


def test_a_post_from_another_host_is_refused(live: Env) -> None:
    own = live.host("indigothread")
    ok = _post(live)
    assert ok not in (403, 404)
    assert _post(live, Origin=own) == ok
    assert _post(live, Origin="null") == ok  # a browser that doesn't say: the token decides
    assert _post(live, Origin=ROOT) == 403
    assert _post(live, Origin="https://elsewhere.example") == 403


def test_a_proxy_that_passes_the_host_on_is_fine(live: Env) -> None:
    heads = {"Origin": "https://bi.acme.example", "X-Forwarded-Host": "bi.acme.example"}
    assert _post(live, **heads) != 403


def test_an_install_with_one_company_leaves_it_to_the_token(live: Env) -> None:
    """Its proxy may rewrite the host, and it has no neighbours."""
    live.app.state.services.settings.tenancy = "single"  # type: ignore[attr-defined]
    try:
        assert _post(live, Origin="https://bi.acme.example") != 403
    finally:
        live.app.state.services.settings.tenancy = "multi"  # type: ignore[attr-defined]


def test_the_cookie_keeps_to_its_host_when_live(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(env.app.state.services.settings, "env", "prod")  # type: ignore[attr-defined]
    env.client.cookies.clear()
    r = env.client.get(ROOT + "/login", headers={"X-Forwarded-Proto": "https"})
    (made,) = [c for c in r.headers.get_list("set-cookie") if "csrf" in c.split("=")[0]]
    assert made.startswith("__Host-othor_csrf=")
    assert "; Secure" in made and "Path=/" in made and "domain" not in made.lower()
    tok = re.match(r"__Host-othor_csrf=([^;]+)", made)[1]  # type: ignore[index]

    def post(cookie: str) -> int:
        env.client.cookies.clear()
        return env.client.post(
            ROOT + "/login", data={"csrf": tok, "email": "x@y.example"},
            headers={"Cookie": f"{cookie}={tok}", "X-Forwarded-Proto": "https"},
        ).status_code  # fmt: skip

    assert post("othor_csrf") == 403  # a name any neighbour could set
    assert post("__Host-othor_csrf") != 403
