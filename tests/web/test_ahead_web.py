# SPDX-License-Identifier: Apache-2.0
"""v0.19 (M19.4): What's ahead on every surface of the sample night's brief: the app page and the
read-only view after the findings, with "How this forecast was made"; the email (a PNG per row,
the text part's sentences); the PDF after the findings' pages, its depth in the appendix."""

from __future__ import annotations

import html
import re

from othor.briefs.words import shown
from othor.mail.messages import BriefMail, brief_email
from tests.ui.mail.test_emails import CO, DAY, OPEN, ST, UNSUB
from tests.web.test_brief_pdf import _brief_id, _issue, _text
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _shown(body: dict) -> list[dict]:
    return [r for r in body["ahead"] if r.get("says")]


def _unforecast(body: dict) -> list[dict]:
    """The sample night's rows with no forecast; from brief rules 20 (#327) each says what its
    reason means."""
    rows = [r for r in body["ahead"] if not r.get("says")]
    assert rows, "the sample night has a headline number with no forecast"
    assert all(r.get("why_more") for r in rows), "and it says what its reason means"
    return rows


def test_the_brief_page_and_the_view_show_whats_ahead_after_the_findings(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    body, _ = _issue(svc, cid)
    assert _shown(body), "the sample night forecasts its headline numbers"
    bid = _brief_id(env, h)
    for path in (f"/brief/{bid}", f"/brief/{bid}/shared"):
        page = env.client.get(h + path).text
        at = page.index('aria-label="What\'s ahead"')
        assert page.index("brief-items" if "brief-items" in page else "<tbody") < at
        sec = page[at : page.index("</section>", at)]
        for r in _shown(body):
            assert r["name"] in sec
        # 0.42 (owner, 27 Nov 2026): no confidence word, no "How this forecast was made"
        assert not re.search(r">(Reliable|Fair|Rough)<", sec)
        assert "How this forecast was made" not in sec and "<details" not in sec
        assert "<svg" in sec
        if body.get("ahead_note"):
            assert body["ahead_note"] in sec
        # an (i) per sentence, on the signed-in page and the read-only link alike (owner, 27 Nov
        # 2026); only the PDF and email put a weak forecast's record under its sentence
        pops = re.findall(r'id="ahead-i-(\w+)"', sec)
        assert pops == [r["metric"] for r in _shown(body)]
        assert sec.count("<dt>How sure</dt>") == len(
            [r for r in _shown(body) if r.get("confidence")]
        )
        assert sec.count("How Othor AI forecasts →") == len(_shown(body))
        assert "ahead-record" not in sec
        # #327 (brief rules 20): a number with no forecast has an (i) of its own, saying what its
        # reason means and what happens next
        whys = re.findall(r'id="ahead-why-(\w+)"', sec)
        assert whys == [r["metric"] for r in _unforecast(body)]
        for r in _unforecast(body):
            assert r["why_more"]["means"] in html.unescape(sec)


def _render(rows: list[dict], **kw: object) -> str:
    from othor.web.templating import templates

    t = templates.env.from_string(
        '{% from "components/ahead.html" import whats_ahead %}{{ whats_ahead(rows, **kw) }}'
    )
    return t.render(rows=rows, kw=kw)


ROW = {
    "metric": "metres",
    "name": "Metres sold",
    "says": "74,778–1,25,290 m expected this week",
    "confidence": {
        "word": "Rough",
        "level": "low",
        "why": "tested on its last 5 periods: inside its range 2 times",
    },
    "depth": {"method": "It follows the trend.", "technical": "ETS(A,A,N) · 80% range (P10–P90)"},
}


def test_a_row_is_its_sentence_and_an_i_a_weak_one_says_so():
    """0.42 (owner, 27 Nov 2026): the sentence, a warning at its end when weak, and an (i) holding
    how sure and how it was made; no word label, no separate links or disclosure."""
    page = _render(
        [ROW, {**ROW, "metric": "dso", "confidence": {**ROW["confidence"], "level": "high"}}]
    )
    weak, sure = page.split('id="ahead-dso"')
    assert "expected this week · a rough estimate <span" in weak
    assert "a rough estimate" not in sure
    for part in (weak, sure):
        body = part.split('class="pop-body"', 1)[1]
        assert "<dt>How sure</dt><dd>Tested on its last 5 periods" in body
        assert "<dt>In detail</dt>" in body and "How Othor AI forecasts →" in body
        assert 'aria-label="How sure, and how this forecast was made"' in part
    assert "Rough" not in page and "ahead-record" not in page
    assert "See its line and range" not in page and 'href="/forecasts' not in page


NO_FORECAST = {
    "metric": "receivables_over_60",
    "name": "Receivables over 60 days",
    "grain": "week",
    "says": None,
    "why": "No trusted forecast yet, as nothing tested did better than repeating its last value",
}
MORE = {
    "means": "Nothing tested on its own past did better than repeating its last value.",
    "next": "It's tested again every night.",
}


def test_a_number_with_no_forecast_has_an_i_saying_what_its_reason_means():
    """#327 (brief rules 20): the reason stays the row's sentence; its (i) says what the reason
    means and what happens next. Still no disclosure and nothing on how sure a forecast is; an
    issue made before rules 20 shows the reason alone."""
    page = _render([{**NO_FORECAST, "why_more": MORE}, {**NO_FORECAST, "metric": "old"}])
    new, old = page.split('id="ahead-old"')
    assert f'<span class="ahead-why">{NO_FORECAST["why"]}</span>' in new
    assert 'id="ahead-why-receivables_over_60"' in new
    assert 'aria-label="Why there is no forecast, and what happens next"' in new
    pop = html.unescape(new.split('class="pop-body"', 1)[1])
    assert f"<dt>What it means</dt><dd>{MORE['means']}</dd>" in pop
    assert f"<dt>What happens next</dt><dd>{MORE['next']}</dd>" in pop
    assert "pop-body" not in old and 'id="ahead-why-' not in old
    assert "<details" not in page and "How sure" not in page
    assert "How Othor AI forecasts" not in page and 'id="ahead-i-' not in page


def test_the_email_shows_a_reason_alone():
    """#327: what a reason means stays behind its (i) in the app; the email shows the reason
    alone, so it stays short (owner, 29 Dec 2026). A row with `why_more` renders exactly as one
    without, in every format and the text part."""
    from tests.ui.mail.test_emails import _brief
    from tests.unit.mail.world import issue_1nov, quiet_from

    body, old_body = issue_1nov(), issue_1nov()
    for b, more in ((body, MORE), (old_body, None)):
        for r in b["ahead"]:
            r.pop("why_more", None)
            if more and not r.get("says"):
                r["why_more"] = more
    for new, old in (
        (_brief(body, "simple"), _brief(old_body, "simple")),
        (_brief(body, "full"), _brief(old_body, "full")),
        (_brief(quiet_from(body)), _brief(quiet_from(old_body))),
    ):
        assert f"Receivables over 60 days: {NO_FORECAST['why']}\n" in new.text
        for words in MORE.values():
            assert words not in new.text and words not in html.unescape(new.html)
        assert (new.text, new.html) == (old.text, old.html)


def test_the_card_and_chart_open_the_numbers_forecast_in_place():
    # owner, 6 Dec 2026: the card and chart open that number's forecast in the side panel, in
    # place; "All forecasts →" (with Forecasts) still goes to the Forecasts page
    page = _render([ROW], fc=True)
    assert 'href="/forecasts?window=4w"' in page and "All forecasts →" in page
    assert 'class="link sec-link"' in page  # the shared section link
    assert "panel=forecast" not in page  # no chart or card in ROW: nothing to open
    from othor.briefs.ahead import _card

    card = _card({}, None, "Metres sold · this week", 100000, 74778, 125290, None, None, None)
    page = _render([{**ROW, "card": card}], fc=True, panel="/brief/b1?date=2026-11-01&")
    a = re.search(
        r'<a class="ahead-visual is-link" href="([^"]+)" data-panel aria-label="([^"]+)">', page
    )
    assert a and a.group(1) == "/brief/b1?date=2026-11-01&amp;panel=forecast&amp;metric=metres"
    assert a.group(2) == "Metres sold: see its forecast"
    assert 'href="/forecasts?number=' not in page
    # the read-only link (no panel) has no link on the card
    assert "ahead-visual is-link" not in _render([{**ROW, "card": card}], fc=False)


def test_a_cards_panel_is_that_numbers_own_forecast(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    body, _ = _issue(svc, cid)
    bid = _brief_id(env, h)
    page = env.client.get(h + f"/brief/{bid}").text
    row = next(r for r in _shown(body) if r.get("card") or r.get("chart"))
    href = re.search(
        r'href="([^"]*panel=forecast&amp;metric=' + row["metric"] + r')" data-panel', page
    )
    assert href, "the card opens its own panel"
    panel = env.client.get(h + href.group(1).replace("&amp;", "&"), headers={"X-Othor-Panel": "1"})
    assert panel.status_code == 200
    text = panel.text
    over = text[text.index('id="overlay"') :]
    # the page under it and the panel over it, as every in-place panel (othor.js swaps both)
    assert 'id="main"' in text and 'class="panel wide' in over
    words = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", over))
    assert row["name"] in over and row["says"].split(" · ")[0] in words
    if row.get("card"):
        assert row["card"]["expected"] in over
    assert "<svg" in over and "How sure" in over
    # no rule copy in the panel's foot (owner, 6 Dec 2026)
    assert "no model" not in text and "Computed in the nightly run" not in text
    # an unknown number: the 404, not an empty panel
    gone = env.client.get(h + f"/brief/{bid}?panel=forecast&metric=no_such_number")
    assert gone.status_code == 404
    # the week panels (Home's and the brief's outlook) keep working
    assert env.client.get(h + f"/brief/{bid}?panel=forecast&week=1").status_code == 200


def test_the_email_has_a_png_per_row_and_the_text_lists_the_sentences(night):  # noqa: F811
    _env, _h, cid, _rid, svc = night
    body, _ = _issue(svc, cid)
    m = BriefMail(
        company_name=CO.name,
        slug=CO.slug,
        timezone=CO.timezone,
        brief_name="Leadership",
        date=DAY,
        body=body,
        words=shown(body, {"source": "template"}),
        email_format="simple",
        run_number=2,
        spec_version=2,
        sources=[],
        owner_email="owner@indigothread.example",
    )
    msg = brief_email(
        m, to="a@indigothread.example", open_url=OPEN, unsubscribe_url=UNSUB, settings=ST
    )
    assert "What’s ahead" in msg.html and "What's ahead" in msg.text
    charted = [r for r in body["ahead"] if r.get("chart")]
    cids = set(re.findall(r'src="cid:([^"]+)"', msg.html))
    assert len({i.cid for i in msg.images} & cids) >= len(charted)
    for r in _shown(body):
        assert f"{r['name']}: {r['says']}" in msg.text
        # 0.42: no confidence word; a weak forecast says so and its record follows, else nothing
        word = r["confidence"]["word"] if r.get("confidence") else None
        assert not word or f"· {word}," not in msg.text
        weak = (r.get("confidence") or {}).get("level") == "low"
        assert (f"{r['says']} · a rough estimate" in msg.text) == weak
    # #327 (brief rules 20): a number with no forecast shows its reason alone, so the email stays
    # short (owner, 29 Dec 2026); what it means stays behind its (i) in the app
    for r in _unforecast(body):
        assert f"{r['name']}: {r['why']}\n" in msg.text
        for words in r["why_more"].values():
            assert words not in msg.text and words not in html.unescape(msg.html)


def test_the_pdf_has_whats_ahead_after_the_findings_and_its_appendix(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    body, _ = _issue(svc, cid)
    bid = _brief_id(env, h)
    r = env.client.get(h + f"/brief/{bid}/pdf?charts=1&appendix=1")
    assert r.headers["content-type"] == "application/pdf"
    text, pdf = _text(r.content)
    pages = [p.extract_text() for p in pdf.pages]
    ahead_at = next(i for i, t in enumerate(pages) if "What’s ahead" in t or "What's ahead" in t)
    # each finding's own page (after page 1's list) comes before What's ahead
    own = [
        next(i for i, t in enumerate(pages) if i > 0 and it["title"][:20] in t)
        for it in body["items"]
    ]
    assert own and max(own) < ahead_at
    assert "Appendix · how each forecast was made" in text
    plain = re.sub(r"\s+", " ", text)
    for row in _shown(body):
        assert row["name"] in plain
    # #327 (brief rules 20): a number with no forecast shows its reason alone, so the PDF stays
    # short (owner, 29 Dec 2026); what it means stays behind its (i) in the app
    for row in _unforecast(body):
        assert row["name"] in plain
        assert row["why_more"]["means"] not in plain and row["why_more"]["next"] not in plain
