# SPDX-License-Identifier: Apache-2.0
"""0.45 · the Ask Othor AI panel fixes found by the recorded Ask test (3 Dec 2026; videos in
~/Desktop/othor-preview/ask-video/2026-12-03/): the open chat in the address (#254), where an
answer lands (#255, #256), a pill's question at once (#257), a side-menu link in one click
(#258), a go pill in place (#259), a new chat turning into the thread at once (#261), the box
growing (#262), charts in a wide panel (#264) and the finding's table on a phone (#268)."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

import pytest

from tests.ui.test_capture_states import serve, session_cookie
from tests.web.conftest import BASE
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

pytestmark = pytest.mark.browser

ASK = "?panel=othor&subject=ask"
TOP_ASK = '.app-header a[data-panel][href*="subject=ask"]'
START_PILL = "#othor-chat .ask-hello button.ans-pill"


@contextlib.contextmanager
def browser(env: Any, size: dict[str, int] | None = None, **kw: Any) -> Iterator[Any]:
    from playwright.sync_api import sync_playwright

    name, val = session_cookie(env).split("=", 1)
    with serve(env.app) as port, sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport=size or {"width": 1440, "height": 900}, **kw)
        ctx.add_cookies(
            [{"name": name, "value": val, "domain": f"indigothread.{BASE}", "path": "/"}]
        )
        pg = ctx.new_page()
        pg.app = f"http://indigothread.{BASE}:{port}"  # type: ignore[attr-defined]
        try:
            yield pg
        finally:
            b.close()


def go(pg: Any, path: str) -> None:
    pg.goto(pg.app + path, wait_until="networkidle")


def answered(pg: Any, n: int = 1) -> None:
    pg.wait_for_function(
        f"() => document.querySelectorAll('#othor-chat article.ans').length >= {n}"
        " && !document.querySelector('#othor-chat .ans-working')",
        timeout=20000,
    )


def c_of(url: str) -> str:
    from urllib.parse import parse_qs, urlsplit

    return (parse_qs(urlsplit(url).query).get("c") or [""])[0]


@pytest.fixture
def background_turns() -> Iterator[None]:
    """As in production: the turn runs beside the request and the panel polls its progress."""
    from othor.chat import turn_job

    was = turn_job.BACKGROUND
    turn_job.BACKGROUND = True
    yield
    turn_job.BACKGROUND = was


def test_the_open_chat_is_in_the_address_and_comes_back(night):  # noqa: F811
    """#254: after a new chat's first question the address carries the chat (c=); Back, closing
    and reopening from the top bar, and the top bar on another page show that chat; New chat
    starts a new one."""
    env, *_ = night
    with browser(env) as pg:
        go(pg, "/sweep")
        pg.locator(TOP_ASK).click()
        pg.wait_for_selector(START_PILL)
        pg.evaluate("() => { window.__mark = 1; }")
        pg.locator(START_PILL).first.click()
        answered(pg)
        c = c_of(pg.url)
        assert c, pg.url
        assert pg.evaluate("() => window.__mark") == 1  # in place, no reload
        # close, then the top bar's Ask Othor AI: the same chat
        pg.locator('#othor-chat a[aria-label="Close"]').first.click()
        pg.wait_for_selector("#othor-chat", state="detached")
        pg.locator(TOP_ASK).click()
        pg.wait_for_selector("#othor-chat .ask-thread")
        assert c_of(pg.url) == c
        # Back (to the closed page), Back again: the chat, from the address
        pg.go_back()
        pg.wait_for_selector("#othor-chat", state="detached")
        pg.go_back()
        pg.wait_for_selector("#othor-chat .ask-thread")
        assert c_of(pg.url) == c
        # another page: its top bar opens the same chat
        pg.locator(".side a.nav-item", has_text="Morning Brief").click()
        pg.wait_for_url("**/brief**")
        pg.wait_for_load_state("networkidle")
        pg.locator(TOP_ASK).click()
        pg.wait_for_selector("#othor-chat .ask-thread")
        assert c_of(pg.url) == c
        # New chat (from Recent) starts a new one, and the top bar keeps to it
        pg.locator("#othor-chat a.ask-recent-btn").click()
        pg.wait_for_selector("#othor-chat a.ask-new-row")
        pg.locator("#othor-chat a.ask-new-row").click()
        pg.wait_for_selector("#othor-chat .ask-hello")
        pg.locator('#othor-chat a[aria-label="Close"]').first.click()
        pg.wait_for_selector("#othor-chat", state="detached")
        pg.locator(TOP_ASK).click()
        pg.wait_for_selector("#othor-chat .ask-hello")
        assert not c_of(pg.url)


def _delay_questions(pg: Any, ms: int) -> None:
    def slow(route: Any) -> None:
        pg.wait_for_timeout(ms)
        route.continue_()

    pg.route("**/othor/reply", slow)


SHOWN = """() => {
  const p = document.querySelector('#othor-chat');
  const th = p.querySelector('.ask-thread');
  const hello = p.querySelector('.ask-hello');
  const box = p.querySelector('#oc-reply');
  return {
    thread: !!th && th.offsetParent !== null,
    users: th ? [...th.querySelectorAll('.msg-user')].map(e => e.textContent) : [],
    working: th ? th.querySelectorAll('.ans-working').length : 0,
    hello_shown: !!hello && hello.offsetParent !== null,
    box_in_foot: !!box && !!box.closest('.ask-side-foot'),
    pills_shown: [...p.querySelectorAll('.ask-hello .ans-pill')].some(e => e.offsetParent),
  };
}"""


def test_a_pill_or_a_typed_question_shows_at_once_as_the_thread(night):  # noqa: F811
    """#257: a pill's question and "Working on it…" show at once (the post takes a while here);
    #261: a new chat turns into the thread at once: the question, the working line, the box at
    the foot, last night's questions gone."""
    env, *_ = night
    with browser(env) as pg:
        go(pg, "/home" + ASK)
        _delay_questions(pg, 1500)
        pill = pg.locator(START_PILL).first
        text = pill.inner_text().strip()
        pill.click()
        pg.wait_for_timeout(250)
        st = pg.evaluate(SHOWN)
        assert st["thread"] and st["users"] == [text] and st["working"] == 1, st
        assert not st["hello_shown"] and not st["pills_shown"] and st["box_in_foot"], st
        answered(pg)
        # an answer's own Ask next pill (or a choice), the same
        nxt = pg.locator(
            "#othor-chat article.ans button.ans-pill, #othor-chat article.ans button.oc-chip"
        ).last
        t2 = nxt.inner_text().strip()
        nxt.click()
        pg.wait_for_timeout(250)
        st = pg.evaluate(SHOWN)
        assert st["users"][-1] == t2 and st["working"] == 1, st

        # a typed question in a new chat
        go(pg, "/home" + ASK)
        _delay_questions(pg, 1500)
        box = pg.locator("#oc-reply")
        box.fill("How did October go?")
        box.press("Enter")
        pg.wait_for_timeout(250)
        st = pg.evaluate(SHOWN)
        assert st["thread"] and st["users"] == ["How did October go?"] and st["working"] == 1, st
        assert not st["hello_shown"] and st["box_in_foot"], st
        assert pg.locator("#oc-reply").input_value() == ""
        answered(pg)
        assert pg.evaluate(SHOWN)["users"] == ["How did October go?"]


NEWEST = """() => {
  const th = document.querySelector('#othor-chat .ask-thread');
  const qs = th.querySelectorAll(':scope > .msg-user');
  const q = qs[qs.length - 1];
  const pad = parseFloat(getComputedStyle(th).paddingTop);
  const max = th.scrollHeight - th.clientHeight;
  return {gap: q.getBoundingClientRect().top - th.getBoundingClientRect().top - pad,
          top: th.scrollTop, max: max};
}"""


def _at_newest(st: dict[str, float]) -> bool:
    """The newest question at the top, or the thread scrolled as far as it goes with it shown."""
    if abs(st["gap"]) <= 2:
        return True
    return st["top"] >= st["max"] - 1 and st["gap"] >= 0


def test_an_answer_lands_under_its_question_slow_or_quick(night, background_turns):  # noqa: F811
    """#255, #256: one rule when an answer lands (from the poll, or in the redraw): the newest
    question at the top of the thread, its answer below it."""
    env, *_ = night
    with browser(env, size={"width": 1440, "height": 700}) as pg:
        go(pg, "/home" + ASK)
        pg.locator(START_PILL).first.click()
        answered(pg)
        st = pg.evaluate(NEWEST)
        assert _at_newest(st), st
        # a follow-up: the answer comes by the poll
        box = pg.locator("#othor-chat #oc-reply")
        box.fill("What did Sweep find?")
        box.press("Enter")
        answered(pg, 2)
        pg.wait_for_timeout(200)
        st = pg.evaluate(NEWEST)
        assert st["top"] > 0 and _at_newest(st), st
        # reopened (a direct load): the same place
        pg.reload(wait_until="networkidle")
        st = pg.evaluate(NEWEST)
        assert st["top"] > 0 and _at_newest(st), st


def test_the_box_grows_to_six_lines_then_scrolls(night):  # noqa: F811
    """#262: Shift+Enter lines grow the reply box, up to about six lines."""
    env, *_ = night
    with browser(env) as pg:
        go(pg, "/home" + ASK)
        pg.locator(START_PILL).first.click()
        answered(pg)
        box = pg.locator("#othor-chat .ask-side-foot #oc-reply")
        h1 = box.evaluate("e => e.getBoundingClientRect().height")
        box.click()
        box.type("one")
        box.press("Shift+Enter")
        box.type("two")
        h2 = box.evaluate("e => e.getBoundingClientRect().height")
        assert h2 > h1 * 1.6, (h1, h2)
        assert box.evaluate("e => e.scrollHeight <= e.clientHeight + 1")  # both lines in view
        for n in range(8):
            box.press("Shift+Enter")
            box.type(f"line {n}")
        h3 = box.evaluate("e => e.getBoundingClientRect().height")
        line = box.evaluate("e => parseFloat(getComputedStyle(e).lineHeight)")
        assert h3 <= line * 6 + 2 and box.evaluate("e => e.scrollHeight > e.clientHeight")


def test_a_side_menu_link_opens_its_page_in_one_click_with_the_panel_open(night):  # noqa: F811
    """#258: the scrim doesn't cover the side menu."""
    env, *_ = night
    with browser(env) as pg:
        go(pg, "/sweep" + ASK)
        a = pg.locator(".side a.nav-item", has_text="Morning Brief")
        box = a.bounding_box()
        assert box
        pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        pg.wait_for_url("**/brief", timeout=8000)


def test_a_go_pill_opens_its_page_in_place_and_charts_keep_their_size(night):  # noqa: F811
    """#259: a go pill to the same section opens in place (no reload); one to another section is
    an ordinary navigation that doesn't fade two pages over each other. #264: a chart in the
    widest panel never grows past its drawn size."""
    env, *_ = night
    with browser(env) as pg:
        go(pg, "/sweep")
        pg.evaluate("() => localStorage.setItem('othor.askWidth', '864')")
        go(pg, "/sweep" + ASK)
        pills = pg.locator(START_PILL)
        texts = [pills.nth(i).inner_text() for i in range(pills.count())]
        pick = next(i for i, t in enumerate(texts) if "South fell" in t)
        pills.nth(pick).click()
        answered(pg)
        assert pg.locator("#othor-chat").evaluate("e => e.getBoundingClientRect().width") > 800
        svg = pg.locator("#othor-chat .ans-chart svg")
        if svg.count():
            assert svg.first.evaluate("e => e.getBoundingClientRect().width") <= 561
        golink = pg.locator("#othor-chat a.ans-pill.is-go").first
        href = golink.get_attribute("href") or ""
        pg.evaluate("() => { window.__mark = 1; }")
        golink.click()
        pg.wait_for_url(f"**{href.split('?')[0]}**", timeout=8000)
        pg.wait_for_load_state("networkidle")
        if href.startswith("/sweep"):
            assert pg.evaluate("() => window.__mark") == 1  # in place
        # the arriving page shows at once: the cross-fade rule for a page with a panel
        css = pg.evaluate(
            "() => [...document.styleSheets].flatMap(s => { try { return [...s.cssRules] }"
            " catch (_) { return [] } }).map(r => r.cssText).join('\\n')"
        )
        assert "::view-transition-new(*)" in css and "#overlay .panel" in css


def test_the_findings_accounts_table_fits_a_phone(night):  # noqa: F811
    """#268: on a 390 px phone the finding panel's accounts table shows every column (or
    scrolls sideways inside its own box)."""
    env, *_ = night
    with browser(env, size={"width": 390, "height": 844}, is_mobile=True, has_touch=True) as pg:
        go(pg, "/sweep")
        href = pg.evaluate(
            "() => [...document.querySelectorAll('a[href*=\"/sweep/finding/\"]')]"
            ".find(a => /invoiced in 90/.test(a.textContent))?.getAttribute('href')"
        )
        assert href
        go(pg, href)
        got = pg.evaluate(
            """() => {
          const t = [...document.querySelectorAll('.panel .table-wrap table')][0];
          const w = t.closest('.table-wrap');
          const panel = w.closest('.panel');
          const last = t.querySelector('thead th:last-child');
          const pr = panel.getBoundingClientRect(), wr = w.getBoundingClientRect();
          return {wrap_right: wr.right, panel_right: pr.right, vw: innerWidth,
                  last_right: last.getBoundingClientRect().right,
                  scroll_w: w.scrollWidth, client_w: w.clientWidth,
                  ox: getComputedStyle(w).overflowX};
        }"""
        )
        assert got["wrap_right"] <= got["vw"] + 1, got
        fits = got["last_right"] <= got["wrap_right"] + 1
        scrolls = got["ox"] in ("auto", "scroll") and got["scroll_w"] > got["client_w"]
        assert fits or scrolls, got
        assert fits, got  # 0.45: it fits, the last column in view


def test_pills_wait_while_an_answer_is_coming(night):  # noqa: F811
    """#270: while an answer is coming, an earlier answer's pills (and choices) are disabled and
    post nothing; they come back when the answer lands."""
    env, *_ = night
    with browser(env) as pg:
        go(pg, "/home" + ASK)
        pg.locator(START_PILL).first.click()
        answered(pg)
        # the post is held in the page (a route callback would hold the test's own clicks too)
        pg.evaluate(
            """() => { const f = window.fetch; window.__asked = 0; window.fetch = (u, o) =>
              String(u).includes('/othor/reply') && !String(u).includes('/stop')
                ? (window.__asked++, new Promise(r => setTimeout(() => r(f(u, o)), 6000)))
                : f(u, o); }"""
        )
        box = pg.locator("#othor-chat #oc-reply")
        box.fill("What did Sweep find?")
        box.press("Enter")
        pg.wait_for_selector("#othor-chat .ans-working")
        older = pg.locator(
            "#othor-chat article.ans button.ans-pill, #othor-chat article.ans button.oc-chip"
        )
        assert older.count()
        assert all(
            older.nth(i).get_attribute("aria-disabled") == "true" for i in range(older.count())
        )
        older.first.click(force=True)  # Playwright itself waits on aria-disabled
        box.fill("And why?")
        box.press("Enter")
        pg.wait_for_timeout(300)
        assert pg.evaluate("() => window.__asked") == 1  # only the question asked
        assert pg.locator("#othor-chat .ans-working").count() == 1  # still coming
        users = pg.locator("#othor-chat .ask-thread > .msg-user").all_inner_texts()
        assert len(users) == 2, users
        answered(pg, 2)
        again = pg.locator("#othor-chat article.ans button.ans-pill").first
        assert again.get_attribute("aria-disabled") is None
