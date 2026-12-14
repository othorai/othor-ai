# SPDX-License-Identifier: Apache-2.0
"""Summary is retired (owner, 3 Dec 2026): /summary opens Home, so old links and emails land,
and the side menu no longer lists it."""

from __future__ import annotations

from tests.web.conftest import signup


def test_summary_opens_home_and_is_off_the_menu(env) -> None:  # type: ignore[no-untyped-def]
    signup(env)
    h = env.host("indigothread")
    for path in ("/summary", "/summary?all=1"):
        r = env.client.get(h + path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/home"
    home = env.client.get(h + "/home").text
    assert 'href="/summary"' not in home and ">Summary<" not in home
