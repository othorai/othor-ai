# SPDX-License-Identifier: Apache-2.0
"""The 100-night page check (the demo review, owner 21 Dec 2026): the 100-night export looked only
at the Leadership PDF, so a page that disagreed with another page, or a word its figures didn't
bear out, went unseen. On a few chosen nights this copies the nights' world as it stands, opens
the app on the copy as the company's super admin, and saves what the owner would see: Home, the
Action plan, Sweep and its Detailed report, one finding panel per detector (each tab), Forecasts,
Look back and the Leadership brief. Then it runs the same checks as CI: `tests.web.pages_agree`
(pages say the same counts and rows) and `tests.guards.word_check` (words match their figures).

The copy is thrown away, so the nights' world (and its PDFs) is never changed. Dev only."""

from __future__ import annotations

import datetime as dt
import html
import re
import shutil
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from fastapi.testclient import TestClient

from othor.core import plugins
from othor.core.config import Settings
from othor.core.models import AppUser, Membership
from othor.core.tenancy import system_scope, tenant_scope
from othor.engine.models import Finding
from othor.mail.relay import MemoryRelay
from othor.migrations.runner import upgrade
from othor.web.app import create_app
from tests.guards.word_check import problems as word_problems
from tests.web.conftest import BASE, ROOT, Clock, Env
from tests.web.pages_agree import problems as page_problems

EMAIL = "pages@indigothread.example"
TABS = ("finding", "test", "metric", "sql", "run")
EE_FEATURES = ["multi_company", "plain_facts", "forecasts", "discover", "look_back"]


def text_of(page: str) -> str:
    """The page's visible words, one element per line (as tests/web/test_same_counts._text)."""
    t = re.sub(r"<script.*?</script>|<style.*?</style>|<svg.*?</svg>", " ", page, flags=re.S)
    t = re.sub(r"<[^>]+>", "\n", t)
    return "\n".join(x for x in (html.unescape(y).strip() for y in t.split("\n")) if x)


def pick(days: list[dt.date], quiet: dt.date, n: int = 10) -> set[dt.date]:
    """About `n` evenly spaced nights, the last night and the quiet night."""
    ordered = sorted(d for d in days if d != quiet)
    if not ordered:
        return {quiet}
    k = len(ordered) - 1
    at = {round(i * k / max(1, n - 1)) for i in range(n)} if k else {0}
    return {ordered[i] for i in at} | {ordered[-1], quiet}


def _licence() -> dict[str, Any]:
    try:  # the Enterprise pages (Forecasts, Look back) need a licence; core-alone has none
        from othor_ee.tests.test_look_back_menu import _key
    except ImportError:
        return {}
    return {"licence": _key(EE_FEATURES)}


def _copy(src: Path, dst: Path) -> None:
    con = sqlite3.connect(src / "meta.db")
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        con.close()
    shutil.copytree(src, dst, dirs_exist_ok=True)


def _sign_in(env: Env, cid: uuid.UUID, host: str) -> None:
    sf = env.app.state.services.sf  # type: ignore[attr-defined]
    with sf() as s, system_scope("100-nights"):
        user = s.scalars(sa.select(AppUser).where(AppUser.email == EMAIL)).first()
        if user is None:
            user = AppUser(email=EMAIL, name="Page Check")
            s.add(user)
            s.flush()
            s.add(Membership(company_id=cid, workspace_id=cid, user_id=user.id, role="owner"))
            s.commit()
    tok = env.csrf(host + "/login")
    r = env.client.post(host + "/login", data={"csrf": tok, "email": EMAIL}, follow_redirects=False)
    assert r.status_code == 303, r.text[:300]
    r = env.client.post(
        host + "/login/code",
        data={"csrf": tok, "code": env.last_code(EMAIL)},
        follow_redirects=False,
    )
    assert r.status_code in (302, 303), r.text[:300]


def _items(issue: str) -> list[str]:
    """The brief page's items: the text from one item number ('01') to the next, as one line."""
    chunks, cur = [], None
    for line in issue.split("\n"):
        if re.fullmatch(r"0[1-9]|[1-9]\d", line):
            if cur:
                chunks.append(" ".join(cur))
            cur = []
        elif cur is not None:
            cur.append(line)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def capture(
    tmp: Path, cid: uuid.UUID, night: dt.date, out: Path, brief_id: uuid.UUID | None
) -> list[str]:
    """Save the night's pages under `out` and return what the checks found."""
    work = out.parent / f".work-{night.isoformat()}"
    shutil.rmtree(work, ignore_errors=True)
    _copy(tmp, work)
    out.mkdir(parents=True, exist_ok=True)
    found: list[str] = []
    try:
        url = f"sqlite:///{work / 'meta.db'}"
        if not plugins.loaded():
            plugins.load(Settings(_env_file=None, env="test"))  # type: ignore[call-arg]
        upgrade(url)
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            db_url=url,
            data_dir=str(work),
            env="test",
            base_domain=BASE,
            mail_relay="memory",
            mail_from_domain="othor.localhost",
            **_licence(),
        )
        relay, clock = MemoryRelay(), Clock()
        clock.t = dt.datetime.combine(night, dt.time(3, 0), tzinfo=dt.UTC)  # 8:30 AM IST
        app = create_app(settings, relay=relay, clock=clock)
        with TestClient(app, base_url=ROOT) as client:
            env = Env(client, relay, clock, app)
            host = env.host("indigothread")
            _sign_in(env, cid, host)
            found = _pages(env, cid, host, out, brief_id)
    except Exception as e:  # one bad night doesn't stop the others
        found.append(f"page capture failed: {type(e).__name__}: {e}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return found


def _pages(env: Env, cid: uuid.UUID, host: str, out: Path, brief_id: uuid.UUID | None) -> list[str]:
    found: list[str] = []
    sf = env.app.state.services.sf  # type: ignore[attr-defined]
    with sf() as s, tenant_scope(cid):
        kinds = dict(s.execute(sa.select(Finding.fingerprint, Finding.detector)).all())
    texts: dict[str, str] = {}

    def get(name: str, path: str, **headers: str) -> str | None:
        r = env.client.get(host + path, headers=headers, follow_redirects=False)
        (out / f"{name}.html").write_text(r.text)
        t = text_of(r.text)
        (out / f"{name}.txt").write_text(t)
        if r.status_code != 200:
            found.append(f"{path}: {r.status_code}")
            return None
        return r.text

    pages = {"home": "/home", "action": "/action-plan", "sweep": "/sweep"}
    if brief_id:
        pages["issue"] = f"/brief/{brief_id}"
    pages |= {"forecasts": "/forecasts", "lookback": "/look-back"}
    for name, path in pages.items():
        page = get(name, path)
        if page is not None:
            texts[name] = text_of(page)
    sweep = (out / "sweep.html").read_text()
    m = re.search(r'href="(/sweep/report[^"]*)"', sweep)
    if m and (page := get("report", html.unescape(m.group(1)))):
        texts["report"] = text_of(page)
    lb = (out / "lookback.html").read_text() if (out / "lookback.html").exists() else ""
    m = re.search(r'href="(/look-back/[0-9a-z-]{8,}[^"]*)"', lb)
    if m and (page := get("lookback-report", html.unescape(m.group(1)))):
        texts["lookback"] = texts.get("lookback", "") + "\n" + text_of(page)

    # one finding panel per detector: the panel alone, as the page opens it, and each tab
    seen: set[str] = set()
    for href, fp in dict.fromkeys(
        re.findall(r'href="(/sweep/finding/([0-9a-f]+)\?run=\d+)"', sweep)
    ):
        kind = kinds.get(fp, fp)
        if kind in seen:
            continue
        seen.add(kind)
        slug = re.sub(r"[^a-z0-9]+", "-", kind.lower()).strip("-")[:40]
        for tab in TABS:
            got = get(
                f"panel-{slug}-{tab}",
                f"{href}&tab={tab}",
                **{"X-Othor-Panel": "overlay", "HX-Request": "true"},
            )
            if got is not None and tab == "finding":
                title = re.search(r'class="panel-title"[^>]*>([^<]+)', got)
                body = " ".join(text_of(got).split("\n"))
                for p in word_problems([html.unescape(title.group(1)) if title else "", body]):
                    found.append(f"panel {kind}: {p}")

    found += page_problems(texts)
    for k, item in enumerate(_items(texts.get("issue", "")), start=1):
        for p in word_problems([item]):
            found.append(f"brief item {k}: {p}")
    return found


def timed(fn: Any, *a: Any) -> tuple[Any, float]:
    t0 = time.monotonic()
    got = fn(*a)
    return got, time.monotonic() - t0
