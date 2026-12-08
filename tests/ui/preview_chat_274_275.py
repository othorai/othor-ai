# SPDX-License-Identifier: Apache-2.0
# mypy: ignore-errors
"""Previews of #274 (an answer arrives softly) and #275 ("All other customers", never a customer
named Other), 0.47. Dev only, run by its path:

    uv run pytest tests/ui/preview_chat_274_275.py -q -s -p no:cacheprovider

The 1 Nov sample night (the 3 Dec night needs the e2e databases; the cap's rest is the same
there), no model (the answers are the cards alone, as a company without a model sees them).
#274: a pill clicked on Home's Ask panel through to the answer, recorded at 1440 and 390 as MP4
and GIF. #275: "Net revenue by customer" before (the 0.46 wording, reproduced by switching the
new handling off) and after, at 1440 and 390. Output: ~/Desktop/othor-preview/next-items/
chat-274-275/, then slides.html."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE, make_env
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import build_night

OUT = Path.home() / "Desktop" / "othor-preview" / "next-items" / "chat-274-275"
PANEL = "/home?panel=othor&subject=ask"
SIZES = ((1440, 900), (390, 844))


def _ask(env, h, text: str) -> str:
    from urllib.parse import parse_qs, urlsplit

    r = _post(
        env,
        h,
        "/othor/reply",
        {"subject": "ask", "text": text, "back": PANEL},
        follow_redirects=False,
    )
    return PANEL + "&c=" + parse_qs(urlsplit(r.headers["location"]).query)["c"][0]


def _video(webm: Path, name: str) -> None:
    if not shutil.which("ffmpeg"):
        return
    mp4, gif = OUT / f"{name}.mp4", OUT / f"{name}.gif"
    subprocess.run(
        [  # noqa: S607
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(webm),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(mp4),
        ],
        check=False,
    )
    w = 960 if name.endswith("1440") else 390
    subprocess.run(
        [  # noqa: S607
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(webm),
            "-vf",
            f"fps=15,scale={w}:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
            str(gif),
        ],
        check=False,
    )


def test_preview(sample, need_sources, tmp_path, monkeypatch) -> None:  # noqa: F811
    from playwright.sync_api import sync_playwright

    from othor.tools import answers

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*"):
        if old.is_file():
            old.unlink()
    with make_env(tmp_path) as env:
        build_night(env, sample)
        h = env.host("indigothread")
        # #275 before: the 0.46 handling (the night's rest ranked by size, "Other (N)")
        with monkeypatch.context() as m:
            m.setattr(answers, "KEPT_TOGETHER", "\0none")
            m.setattr(answers, "rest_label", lambda rd, by, n=0: f"Other ({n})" if n else "Other")
            before = _ask(env, h, "Net revenue by customer")
        after = _ask(env, h, "Net revenue by customer")
        name, val = session_cookie(env).split("=", 1)
        with serve(env.app) as port, sync_playwright() as p:
            app = f"http://indigothread.{BASE}:{port}"
            b = p.chromium.launch()
            cookie = {"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}
            for tag, url in (("1-before", before), ("2-after", after)):
                for w, hgt in SIZES:
                    c = b.new_context(viewport={"width": w, "height": hgt}, device_scale_factor=2)
                    c.add_cookies([cookie])
                    pg = c.new_page()
                    pg.goto(app + url, wait_until="networkidle")
                    pg.locator("#othor-chat .ans-table").last.scroll_into_view_if_needed()
                    pg.wait_for_timeout(400)
                    pg.screenshot(path=str(OUT / f"02-275-other-{tag}-{w}.png"))
                    c.close()
            # #274: a pill on Home's Ask panel, through to the answer
            raw = OUT / "_raw"
            for w, hgt in SIZES:
                kw = {"is_mobile": True, "has_touch": True} if w < 700 else {}
                c = b.new_context(
                    viewport={"width": w, "height": hgt},
                    record_video_dir=str(raw),
                    record_video_size={"width": w, "height": hgt},
                    **kw,
                )
                c.add_cookies([cookie])
                pg = c.new_page()
                pg.goto(app + PANEL, wait_until="networkidle")
                pg.wait_for_timeout(900)
                pg.locator("#othor-chat .ask-hello button.ans-pill").first.click()
                pg.wait_for_selector("#othor-chat article.ans.is-arriving", timeout=60000)
                pg.wait_for_timeout(1800)
                pg.screenshot(path=str(OUT / f"01-274-answer-arrived-{w}.png"))
                video = pg.video
                c.close()
                webm = OUT / f"01-274-answer-arrives-{w}.webm"
                video.save_as(str(webm))
                _video(webm, f"01-274-answer-arrives-{w}")
                webm.unlink(missing_ok=True)
            b.close()
            shutil.rmtree(raw, ignore_errors=True)
    subprocess.run(
        [sys.executable, str(Path.home() / ".claude" / "scripts" / "slideshow.py"), str(OUT)],
        check=False,
    )
    print("previews in", OUT)
