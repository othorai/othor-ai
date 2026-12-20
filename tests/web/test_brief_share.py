# SPDX-License-Identifier: Apache-2.0
"""Share from the brief's ⋯ menu (0.42, docs/plans/brief-share.md) on the 1 Nov night: one panel
over the brief (or over the Morning Brief list) for who gets it and when. The Delivery fields and
recipient rows are Edit brief's own partial; add, remove, Undo, a field change, Send now and Send
today's only post in place and come back to the panel with a toast. Super admin and admins only.
Needs `make dev && make seed`."""

from __future__ import annotations

import datetime as dt
import html
import re

import sqlalchemy as sa

from othor.briefs.models import Brief, BriefVersion, Recipient
from othor.core.models import Company, Membership
from othor.core.tenancy import tenant_scope
from othor.jobs.models import Job
from othor.jobs.runner import WorkerContext, run_pending
from othor.mail import delivery
from othor.mail.models import LinkToken
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401

INPLACE = {"X-Othor-Inplace": "1"}
DAY = dt.date(2026, 11, 1)
SIX = dt.datetime(2026, 11, 1, 0, 30, tzinfo=dt.UTC)  # 6:00 AM IST
PRIYA = "priya@indigothread.example"


def _bid(svc, cid):  # type: ignore[no-untyped-def]
    with svc.sf() as s, tenant_scope(cid):
        return s.scalars(sa.select(Brief.id)).one()


def _text(page: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def _panel(page: str) -> str:
    return page[page.index('id="overlay"') :]


def _menu(page: str) -> str:
    more = page[page.index('class="use top-more"') :]
    return more[: more.index("</details>")]


def _post(env, h, path, data=None, **kw):  # type: ignore[no-untyped-def]
    tok = env.csrf(h + "/brief")
    return env.client.post(h + path, data={"csrf": tok, **(data or {})}, **kw)


def _sent_at_six(svc, cid):  # type: ignore[no-untyped-def]
    """The 06:00 email of 1 Nov to the brief's recipients (the owner), as the delivery sends it."""
    with svc.sf() as s, tenant_scope(cid):
        c = s.scalars(sa.select(Company).where(Company.id == cid)).one()
        out = delivery.deliver_brief(
            s, svc.settings, svc.key, svc.relay, c, _bid(svc, cid), DAY, SIX
        )
    assert out.status == "sent" and out.sent >= 1


def _jobs(svc):  # type: ignore[no-untyped-def]
    run_pending(WorkerContext(svc.settings, svc.sf, svc.key, clock=svc.clock, relay=svc.relay))


def _add(env, h, bid, name, email, headers=None, **extra):  # type: ignore[no-untyped-def]
    back = f"/brief/{bid}?panel=share"
    return _post(
        env,
        h,
        f"/brief/{bid}/recipients",
        {"r_name": name, "r_email": email, "back": back, "via": "share", **extra},
        follow_redirects=False,
        headers=headers or {},
    )


def _rid(svc, cid, email):  # type: ignore[no-untyped-def]
    with svc.sf() as s, tenant_scope(cid):
        return s.scalars(sa.select(Recipient.id).where(Recipient.email == email)).one()


def test_share_is_in_the_brief_menu_in_place_of_recipients(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    page = env.client.get(h + f"/brief/{bid}").text
    menu = _menu(page)
    assert f'role="menuitem" href="/brief/{bid}?panel=share">Share<' in menu
    assert "Recipients · " not in menu and "tab=delivery" not in menu
    # the order: ‹ Yesterday · Share · Edit brief · Recipients' view · Refresh everything
    assert menu.index(">Share<") < menu.index(">Edit brief<") < menu.index("Recipients’ view")
    # on a phone, Download PDF moves into the menu (desktop unchanged: the bar keeps its button)
    assert 'data-dialog-open="pdf-dlg"' in menu and "md:hidden" in menu
    bar = page[page.index('id="app-actions"') : page.index('class="use top-more"')]
    assert "Download PDF" in bar and "hidden md:inline-flex" in bar


def test_the_panel_reuses_edit_briefs_delivery_partial(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    page = env.client.get(h + f"/brief/{bid}?panel=share").text
    panel = _panel(page)
    t = _text(panel)
    assert 'aria-label="Share"' in panel
    assert "Share · Leadership" in t and "Emailed every day at 6:00 AM IST" in t
    for name in ("schedule", "time", "email_format", "r_name", "r_email"):
        assert f'name="{name}"' in panel, name
    assert "Recipients · 1" in t and "Delivery" in t
    # the super admin is called what People calls them (17 Dec 2026), never "Owner"
    assert "uk@indigothread.example · Super admin · Not sent today’s yet" in t
    assert "· Owner" not in t
    # no rule lines in the panel; the toasts say what happened
    assert "Recipients get the email" not in t
    # Edit brief › Delivery is unchanged: the same fields, rows and hidden forms, and its hint
    edit = _panel(env.client.get(h + f"/brief/{bid}/edit?tab=delivery").text)
    for name in ("schedule", "time", "email_format", "r_name", "r_email"):
        assert f'name="{name}"' in edit, name
    assert 'id="add-recipient"' in edit and "Recipients get the email and a read-only link." in edit
    assert "Not sent today’s yet" not in edit and "Send now" not in edit
    # every form in the panel posts in place
    forms = [f for f in re.findall(r"<form\b[^>]*>", panel) if 'method="post"' in f]
    assert forms and all("data-inplace" in f for f in forms), forms


def test_my_suggestion_is_the_person_todays_question_is_for(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    panel = _panel(env.client.get(h + f"/brief/{bid}?panel=share").text)
    t = _text(panel)
    assert "Priya Menon · Head of Sales" in t and "My suggestion" in t
    assert "Today’s question is for Priya" in t
    # a Business Model owner has a name and no email: Add fills the name, the cursor in Email
    m = re.search(r'href="([^"]*fill=[^"]*)"[^>]*>Add<', panel)
    assert m, "Add on the suggestion"
    filled = _panel(env.client.get(h + html.unescape(m.group(1))).text)
    assert re.search(r'name="r_name"[^>]*value="Priya Menon"', filled.replace("\n", " "))
    assert re.search(r'id="f-r_email"[^>]*autofocus', filled.replace("\n", " "))


def test_add_from_the_panel_comes_back_to_it(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    r = _add(env, h, bid, "Priya Menon", PRIYA, suggested="ask_today")
    assert r.status_code == 303
    to = r.headers["location"]
    assert to.startswith(f"/brief/{bid}?panel=share") and "added=" in to
    page = env.client.get(h + to).text
    t = _text(_panel(page))
    assert "Added Priya Menon · gets the brief from tomorrow 6:00 AM IST" in t
    assert "Recipients · 2" in t and "Today’s question is for Priya" not in t
    row = _panel(page).split("Priya Menon", 1)[1][:400]
    assert 'class="change new">New<' in row
    (ev,) = [e for e in env.events("brief.recipient_added") if e.after.get("email") == PRIYA]
    assert ev.after["via"] == "share" and ev.after["suggested"] == "ask_today"
    # a bad address adds nothing; in place it's the error toast
    r = _add(env, h, bid, "X", "not-an-email", headers=INPLACE)
    assert r.status_code == 422 and r.headers.get("X-Othor-Toast") == "1"
    with svc.sf() as s, tenant_scope(cid):
        assert s.scalar(sa.select(sa.func.count()).select_from(Recipient)) == 2


def test_remove_stops_their_links_and_undo_adds_them_back(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    _add(env, h, bid, "Priya Menon", PRIYA)
    _sent_at_six(svc, cid)
    rid = _rid(svc, cid, PRIYA)
    r = _post(
        env,
        h,
        f"/brief/{bid}/recipients/{rid}/remove",
        {"back": f"/brief/{bid}?panel=share"},
        follow_redirects=False,
    )
    to = r.headers["location"]
    assert to.startswith(f"/brief/{bid}?panel=share") and "removed=" in to
    with svc.sf() as s, tenant_scope(cid):
        assert s.get(Recipient, rid).status == "removed"
        assert all(
            x.revoked_at is not None
            for x in s.scalars(sa.select(LinkToken).where(LinkToken.recipient_id == rid))
        )
    (ev,) = env.events("brief.recipient_removed")
    assert ev.before == {"email": PRIYA} and ev.after["links_stopped"] == 2
    assert ev.after["via"] == "share"
    panel = _panel(env.client.get(h + to).text)
    assert "Removed Priya Menon · their links stopped" in _text(panel)
    dock = panel.split('class="toast-dock"', 1)[1]
    undo = re.search(r'<form[^>]*action="(/brief/[^"]+/recipients)"[^>]*>(.*?)</form>', dock, re.S)
    assert undo and 'name="undo" value="1"' in undo.group(2) and PRIYA in undo.group(2)
    r = _post(
        env,
        h,
        undo.group(1),
        {
            "r_email": PRIYA,
            "r_name": "Priya Menon",
            "undo": "1",
            "via": "share",
            "back": f"/brief/{bid}?panel=share",
        },
        follow_redirects=False,
    )
    with svc.sf() as s, tenant_scope(cid):
        assert s.get(Recipient, rid).status == "active"
    last = env.events("brief.recipient_added")[-1]
    assert last.after == {"email": PRIYA, "undo": True, "via": "share"}


def test_a_delivery_change_saves_a_version_with_undo(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)

    def versions() -> list[BriefVersion]:
        with svc.sf() as s, tenant_scope(cid):
            return list(
                s.scalars(
                    sa.select(BriefVersion)
                    .where(BriefVersion.brief_id == bid)
                    .order_by(BriefVersion.number)
                )
            )

    before = versions()
    fields = {"schedule": "daily", "time": "07:00", "email_format": "simple"}
    r = _post(env, h, f"/brief/{bid}/share/delivery", fields, follow_redirects=False)
    assert r.status_code == 303 and "changed=time" in r.headers["location"]
    now = versions()
    assert len(now) == len(before) + 1
    assert now[-1].reason == "Share" and now[-1].body["time"] == "07:00"
    # only Delivery changed: the rest of the brief is the same bytes
    assert {k: v for k, v in now[-1].body.items() if k != "time"} == {
        k: v for k, v in before[-1].body.items() if k != "time"
    }
    assert env.events("brief.changed")
    page = env.client.get(h + r.headers["location"]).text
    t = _text(_panel(page))
    assert "Time changed to 7:00 AM IST · from tomorrow" in t
    assert "Emailed every day at 7:00 AM IST" in t
    # the same values again: no new version
    _post(env, h, f"/brief/{bid}/share/delivery", fields, follow_redirects=False)
    assert len(versions()) == len(now)
    # a time that isn't one changes nothing
    r = _post(env, h, f"/brief/{bid}/share/delivery", {**fields, "time": "7am"}, headers=INPLACE)
    assert r.status_code == 422 and len(versions()) == len(now)
    # Undo puts the time back (a version of its own)
    undo = re.search(
        r'<form[^>]*action="(/brief/[^"]+/share/delivery)"[^>]*>(.*?)</form>',
        _panel(page).split('class="toast-dock"', 1)[1],
        re.S,
    )
    assert undo and 'value="06:00"' in undo.group(2)
    _post(env, h, undo.group(1), {**fields, "time": "06:00", "undo": "1"})
    assert versions()[-1].body["time"] == "06:00"


def test_send_now_goes_to_who_hasnt_had_todays_issue(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    _sent_at_six(svc, cid)
    t = _text(_panel(env.client.get(h + f"/brief/{bid}?panel=share").text))
    assert "Got today’s · 6:00 AM IST" in t and "Everyone here has today’s brief" in t
    assert re.search(
        r'<button class="btn primary"[^>]*disabled[^>]*>Send now<',
        _panel(env.client.get(h + f"/brief/{bid}?panel=share").text),
    )
    _add(env, h, bid, "Priya Menon", PRIYA)
    panel = _panel(env.client.get(h + f"/brief/{bid}?panel=share").text)
    t = _text(panel)
    assert "Priya Menon hasn’t had today’s brief" in t and "Not sent today’s yet" in t
    assert re.search(r'<button class="btn primary" type="submit"[^>]*>Send now<', panel)
    sent_before = len(env.relay.outbox)
    r = _post(env, h, f"/brief/{bid}/share/send", follow_redirects=False)
    assert r.status_code == 303 and "sent=" in r.headers["location"]
    _post(env, h, f"/brief/{bid}/share/send", follow_redirects=False)  # a second press
    with svc.sf() as s, tenant_scope(cid):
        jobs = s.scalars(
            sa.select(Job).where(Job.kind == "deliver", Job.dedupe_key.like("deliver:share:%"))
        ).all()
    assert len(jobs) == 1 and jobs[0].payload["only"] == [str(_rid(svc, cid, PRIYA))]
    sending = _text(_panel(env.client.get(h + r.headers["location"]).text))
    assert "Sending to 1…" in sending
    (ev,) = env.events("brief.share_sent")
    assert ev.after["recipients"] == 1 and ev.after["job"] == str(jobs[0].id)
    _jobs(svc)
    mails = [m.to for m in env.relay.outbox[sent_before:] if "sign-in code" not in m.subject]
    assert mails == [PRIYA]
    panel = _panel(env.client.get(h + r.headers["location"]).text)
    t = _text(panel)
    assert "Sent today’s brief to Priya Menon" in t
    assert "Everyone here has today’s brief" in t and "Sent today’s · " in t
    # nothing is sent twice: the job again, or Send now again, emails no one
    _post(env, h, f"/brief/{bid}/share/send")
    _jobs(svc)
    assert [m.to for m in env.relay.outbox[sent_before:] if "sign-in code" not in m.subject] == [
        PRIYA
    ]


def test_send_now_is_off_with_its_reason(night):  # noqa: F811
    from othor.briefs import service

    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    # email off in Settings
    with svc.sf() as s, tenant_scope(cid):
        s.scalars(sa.select(Company).where(Company.id == cid)).one().email_delivery = False
        s.commit()
    t = _text(_panel(env.client.get(h + f"/brief/{bid}?panel=share").text))
    assert "Email is off in Settings" in t
    with svc.sf() as s, tenant_scope(cid):
        s.scalars(sa.select(Company).where(Company.id == cid)).one().email_delivery = True
        base = s.scalars(sa.select(Brief)).one()
        body = {**service.current(s, base).body, "name": "Sales", "schedule": "weekly", "on": "mon"}
        new = service.create(s, body, actor="test")
        s.commit()
        nid = new.id
    # a brief with no issue today (a Weekly brief between issues)
    t = _text(_panel(env.client.get(h + f"/brief/{nid}?panel=share").text))
    assert "No issue to send today" in t and "Emailed every Monday at 6:00 AM IST" in t
    r = _post(env, h, f"/brief/{nid}/share/send", follow_redirects=False)
    assert r.status_code == 303
    with svc.sf() as s, tenant_scope(cid):
        assert not s.scalars(sa.select(Job).where(Job.dedupe_key.like("deliver:share:%"))).all()


def test_send_todays_only_to_someone_not_on_the_list(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    _sent_at_six(svc, cid)
    sent_before = len(env.relay.outbox)
    r = _post(
        env,
        h,
        f"/brief/{bid}/share/once",
        {
            "r_name": "Guest",
            "r_email": "guest@partner.example",
            "back": f"/brief/{bid}?panel=share",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303 and "sent=" in r.headers["location"]
    with svc.sf() as s, tenant_scope(cid):
        g = s.scalars(sa.select(Recipient).where(Recipient.email == "guest@partner.example")).one()
        assert g.status == "once"
    (ev,) = env.events("brief.sent_once")
    assert ev.after["email"] == "guest@partner.example"
    _jobs(svc)
    assert [m.to for m in env.relay.outbox[sent_before:] if "sign-in code" not in m.subject] == [
        "guest@partner.example"
    ]
    t = _text(_panel(env.client.get(h + f"/brief/{bid}?panel=share").text))
    assert "Recipients · 1" in t  # a one-off isn't a recipient
    assert "guest@partner.example · Sent once · today " in t
    # someone already on the brief isn't sent a one-off (Send now covers them)
    r = _post(
        env,
        h,
        f"/brief/{bid}/share/once",
        {"r_email": "uk@indigothread.example"},
        headers=INPLACE,
    )
    assert r.status_code == 422 and r.headers.get("X-Othor-Toast") == "1"


def test_one_off_sends_are_capped_at_ten_a_day(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    for i in range(10):
        r = _post(
            env,
            h,
            f"/brief/{bid}/share/once",
            {"r_email": f"g{i}@partner.example"},
            headers=INPLACE,
        )
        assert r.status_code in (200, 303), (i, r.status_code)
    r = _post(
        env, h, f"/brief/{bid}/share/once", {"r_email": "g10@partner.example"}, headers=INPLACE
    )
    assert r.status_code == 429 and r.headers.get("X-Othor-Toast") == "1"
    with svc.sf() as s, tenant_scope(cid):
        n = s.scalar(
            sa.select(sa.func.count()).select_from(Recipient).where(Recipient.status == "once")
        )
    assert n == 10


def test_only_admins_share(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    tok = env.csrf(h + "/brief")
    with svc.sf() as s, tenant_scope(cid):
        s.execute(sa.update(Membership).values(role="member"))
        s.commit()
    page = env.client.get(h + f"/brief/{bid}").text
    assert "?panel=share" not in page
    assert "?panel=share" not in env.client.get(h + "/brief").text
    # Members 2.0: a member is refused (the panel is outside a member's allow-list: 404)
    assert env.client.get(h + f"/brief/{bid}?panel=share").status_code in (403, 404)
    rid = _rid(svc, cid, "uk@indigothread.example")
    for path, data in (
        (f"/brief/{bid}/recipients", {"r_email": PRIYA}),
        (f"/brief/{bid}/recipients/{rid}/remove", {}),
        (f"/brief/{bid}/share/delivery", {"time": "07:00"}),
        (f"/brief/{bid}/share/send", {}),
        (f"/brief/{bid}/share/once", {"r_email": "g@partner.example"}),
    ):
        r = env.client.post(h + path, data={"csrf": tok, **data}, headers=INPLACE)
        assert r.status_code in (403, 404), path
    with svc.sf() as s, tenant_scope(cid):
        assert s.scalar(sa.select(sa.func.count()).select_from(Recipient)) == 1
        s.execute(sa.update(Membership).values(role="admin"))
        s.commit()
    assert "?panel=share" in env.client.get(h + f"/brief/{bid}").text


def test_the_brief_card_has_its_own_menu(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    page = env.client.get(h + "/brief").text
    card = page[page.index('class="card-stack') :]
    card = card[: card.index("</details>")]
    # outside the card's link (a link can't hold a menu)
    assert card.index("</a>") < card.index('class="use card-more"')
    assert f'href="/brief?panel=share&amp;b={bid}">Share<' in card
    assert f'href="/brief/{bid}/edit">Edit brief<' in card
    # Share opens the panel over the list, in place; × returns to the list
    listing = env.client.get(h + f"/brief?panel=share&b={bid}").text
    panel = _panel(listing)
    assert "Share · Leadership" in _text(panel) and "Briefs · 1" in _text(listing)
    assert 'aria-label="Close"' in panel and 'href="/brief"' in panel
    assert f'name="back" value="/brief?panel=share&amp;b={bid}' in panel
    # an add from there comes back over the list, and the card's count updates with it
    r = _post(
        env,
        h,
        f"/brief/{bid}/recipients",
        {"r_name": "Priya Menon", "r_email": PRIYA, "back": f"/brief?panel=share&b={bid}"},
        follow_redirects=False,
    )
    assert r.headers["location"].startswith(f"/brief?panel=share&b={bid}")
    after = env.client.get(h + r.headers["location"]).text
    assert "2 recipients" in after and "Recipients · 2" in _text(_panel(after))


def test_a_back_off_the_site_goes_to_edit_brief(night):  # noqa: F811
    env, h, cid, _r, svc = night
    bid = _bid(svc, cid)
    r = _post(
        env,
        h,
        f"/brief/{bid}/recipients",
        {"r_email": PRIYA, "back": "https://evil.example/x"},
        follow_redirects=False,
    )
    assert r.headers["location"] == f"/brief/{bid}/edit?tab=delivery"
