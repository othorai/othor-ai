# SPDX-License-Identifier: Apache-2.0
# mypy: ignore-errors
"""Preview of "One word, many ways to say it" (the Business Model's ⋯ menu, owner 6 Dec 2026).
Dev only, run by its path:

    uv run pytest tests/ui/preview_words_pdf.py -q -s -p no:cacheprovider

The 1 Nov sample night: the PDF as an admin downloads it, and the Business Model page with its
⋯ menu open at 1440. Output: ~/Desktop/othor-preview/words-pdf/ (page images are made from the
PDF outside this script)."""

from __future__ import annotations

from pathlib import Path

from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE, make_env
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import build_night

OUT = Path.home() / "Desktop" / "othor-preview" / "words-pdf"


def test_preview(sample, need_sources, tmp_path) -> None:  # noqa: F811
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    with make_env(tmp_path) as env:
        build_night(env, sample)
        h = env.host("indigothread")
        r = env.client.get(h + "/ontology/words.pdf")
        assert r.status_code == 200, r.status_code
        (OUT / "Indigo Thread Co. · Words Othor AI uses.pdf").write_bytes(r.content)
        name, val = session_cookie(env).split("=", 1)
        with serve(env.app) as port, sync_playwright() as p:
            app = f"http://indigothread.{BASE}:{port}"
            b = p.chromium.launch()
            cookie = {"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}
            c = b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
            c.add_cookies([cookie])
            pg = c.new_page()
            pg.goto(app + "/ontology", wait_until="networkidle")
            pg.locator("details.top-more summary").first.click()
            pg.wait_for_timeout(400)
            pg.screenshot(path=str(OUT / "00-menu-open-1440.png"))
            c.close()
            b.close()
    print("previews in", OUT)
