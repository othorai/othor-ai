# SPDX-License-Identifier: Apache-2.0
"""0.52 (owner, 7 Dec 2026), on the sample night's pages:

- a forecast breach's words and its chart read in one scale: its figures and its chart's are one
  group, lakh only while all are under ₹1 Cr ('₹0.94 Cr against the ₹0.55 Cr expected' beside
  '31 Aug · ₹0.94 Cr' on a chart that peaks at ₹1.02 Cr, never '₹94.2 L' or '₹102 L');
- a company that switches its currency in Settings sees the night's stored forecast words (What's
  ahead's sentence, its card, its chart) in the new currency at once, as the charts drawn at
  display already are: no '₹56.7 Cr expected' beside a '$541M' bar. Nothing stored changes."""

from __future__ import annotations

import re
from typing import Any

import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from tests.web.test_brief_pdf import _brief_id, _issue
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_currency_floor import _set
from tests.web.test_sweep_web import night  # noqa: F401
from tests.web.test_typed_figures import SVG, TEXT, _text

MONEY = re.compile(r"[₹$][\d.,]+(?: Cr| L|[KMB])?")


def _breach(svc: Any, cid: Any, rid: Any) -> str:
    from othor.engine.models import Finding

    with svc.sf() as s, tenant_scope(cid):
        rows = s.scalars(sa.select(Finding).where(Finding.run_id == rid)).all()
        return next(
            r.fingerprint
            for r in rows
            if r.detector == "forecast_breach" and (r.body.get("slots") or {}).get("unit") == "inr"
        )


def _scale(fig: str) -> str:
    return next((u for u in (" Cr", " L", "M", "K", "B") if fig.endswith(u)), "")


def _chart_figures(page: str) -> list[str]:
    out = []
    for _unit, body in SVG.findall(page):
        for t in TEXT.findall(body):
            t = re.sub(r"<[^>]+>", "", t).replace("&amp;", "&")
            out += MONEY.findall(t)
    return out


def test_a_breach_reads_one_scale_in_words_and_chart(night):  # noqa: F811
    env, h, cid, rid, svc = night
    fp = _breach(svc, cid, rid)
    page = env.client.get(f"{h}/sweep/finding/{fp}", headers={"HX-Request": "true"}).text
    fig = r"([₹$][\d.,]+(?: Cr| L)?)"
    words = re.search(fig + r" against the " + fig + r" expected", _text(page))
    assert words, "the breach's words"
    scale = _scale(words.group(1))
    assert _scale(words.group(2)) == scale
    chart = next(b for _u, b in SVG.findall(page) if re.search(r"\d{1,2} \w{3} · [₹$]", b))
    figs = _chart_figures(f'<svg data-unit="currency">{chart}</svg>')
    assert figs, "the breach's chart"
    assert {_scale(f) for f in figs} == {scale}, (words.group(0), figs)
    # the sample's chart peaks at ₹1.02 Cr: the whole group reads in crore (owner, 7 Dec 2026)
    assert scale == " Cr" and words.group(0).startswith("₹0.94 Cr against the ₹0.55 Cr"), words
    assert not any(re.fullmatch(r"₹\d{3,}(\.\d+)? L", f) for f in figs), figs  # never '₹102 L'
    dated = re.search(r"\d{1,2} \w{3} · ([₹$][\d.,]+(?: Cr| L)?)", page)
    assert dated and dated.group(1) == words.group(1), "the dated label reads as the words do"


def _ahead(page: str) -> str:
    at = page.index('aria-label="What\'s ahead"')
    return page[at : page.index("</section>", at)]


def test_a_currency_switch_shows_whats_ahead_in_the_new_currency(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    stored, _ = _issue(svc, cid)
    net = next(r for r in stored["ahead"] if r["metric"] == "net_revenue")
    assert net["says"].startswith("₹") and "₹" in net["card"]["high"]
    assert _set(env, h, "currency", "USD").status_code == 200
    bid = _brief_id(env, h)
    for path in (f"/brief/{bid}", f"/brief/{bid}/shared"):
        sec = _ahead(env.client.get(h + path).text)
        row = sec[sec.index('id="ahead-net_revenue"') :]
        row = row[: row.index('class="ahead-row"', 10) if 'class="ahead-row"' in row[10:] else None]
        text = _text(row)
        assert "₹" not in text, (path, text)
        assert re.search(r"\$[\d.]+M expected for FY27 \(\$[\d.]+–[\d.]+M\)", text), text
        figs = _chart_figures(row)
        assert figs and all(f.startswith("$") for f in figs), figs  # its bar and its chart
    # Home's What's ahead and the email read the same issue as shown
    home = _text(env.client.get(h + "/home").text)
    assert "₹56" not in home
    from othor.briefs.models import Brief, BriefIssue
    from othor.core.models import Company
    from othor.mail.delivery import brief_mail

    with svc.sf() as s, tenant_scope(cid):
        co = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        issue = s.scalars(sa.select(BriefIssue).order_by(BriefIssue.date.desc())).first()
        brief = s.scalars(sa.select(Brief).where(Brief.id == issue.brief_id)).one()
        m = brief_mail(s, co, brief, issue, svc.settings)
    mail_net = next(r for r in m.body["ahead"] if r["metric"] == "net_revenue")
    assert mail_net["says"].startswith("$") and m.currency == "USD"
    assert all("₹" not in str(mail_net["card"][k]) for k in ("expected", "low", "high"))
    # nothing stored changed (display only; the run replays as sealed)
    again, _ = _issue(svc, cid)
    assert again == stored
