# SPDX-License-Identifier: Apache-2.0
"""Home's side panels alone (0.61, speed): opened by the panel's own script over Home as it was
drawn (X-Othor-Panel: overlay), Ask Othor AI, System Health and Contact us come back as the panel
alone, as the finding panel does (item 20), so Home isn't drawn again (0.7–1.2 s on othor.ai);
Ask Othor AI reads nothing of Home. A refresh or shared link (no header) gets the whole page as
before. Needs `make dev && make seed`."""

from __future__ import annotations

import pytest

from othor.web import home_view as hv
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

ALONE = {"X-Othor-Panel": "overlay"}


def test_ask_othor_ai_comes_alone_without_reading_home(night, monkeypatch):  # noqa: F811
    env, h, *_ = night
    whole = env.client.get(h + "/home?panel=othor&subject=ask")
    assert (
        whole.status_code == 200 and 'id="main"' in whole.text and 'id="othor-chat"' in whole.text
    )
    monkeypatch.setattr(hv, "page", lambda *a, **k: pytest.fail("Home was read"))
    r = env.client.get(h + "/home?panel=othor&subject=ask", headers=ALONE)
    assert r.status_code == 200
    assert 'id="main"' not in r.text and '<div id="overlay">' in r.text
    assert 'id="othor-chat"' in r.text and 'aria-label="Close"' in r.text
    # the same chat as in the whole page: its close goes back to Home
    assert 'href="/home"' in r.text
    # the old Questions link opens the same chat alone
    q = env.client.get(h + "/home?panel=questions", headers=ALONE)
    assert 'id="othor-chat"' in q.text and 'id="main"' not in q.text


def test_system_health_comes_alone_with_the_same_lights(night):  # noqa: F811
    env, h, *_ = night
    whole = env.client.get(h + "/home?panel=lights").text
    r = env.client.get(h + "/home?panel=lights", headers=ALONE)
    assert r.status_code == 200 and 'id="main"' not in r.text
    assert "System Health" in r.text

    def lights(page: str) -> str:  # the panel, from its scrim to its end
        part = page[page.index('<div id="overlay">') :]
        part = part[part.index('<a class="scrim"') :]
        return " ".join(part[: part.index("</aside>")].split())

    assert lights(r.text) == lights(whole)


def test_no_header_or_no_panel_is_the_whole_page(night):  # noqa: F811
    env, h, *_ = night
    assert 'id="main"' in env.client.get(h + "/home?panel=othor&subject=ask").text
    assert 'id="main"' in env.client.get(h + "/home", headers=ALONE).text
