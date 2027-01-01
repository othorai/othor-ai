# SPDX-License-Identifier: Apache-2.0
"""Email messages built from Jinja2 templates (docs/09: plain HTML, one column, 640 px, inline
CSS, a text part, images inline by cid:). Every number in an email comes from a stored result
(the brief issue, the run, the Ontology); nothing here computes one and no model is called.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from othor.briefs.outlook import plain_line
from othor.briefs.schedule import since_word
from othor.core import fmt, numbers
from othor.core.config import Settings
from othor.core.numbers import N
from othor.mail import images
from othor.mail.relay import InlineImage, Message

env = Environment(
    loader=FileSystemLoader(str(Path(__file__).parent / "templates")),
    autoescape=select_autoescape(["html"]),
    keep_trailing_newline=True,
    undefined=StrictUndefined,
)
env.globals["fmt"] = fmt
numbers.install(env)  # 0.52: figures print as typed values (`N.x(v) | show`)

ON_PLAN = ("in band", "within its usual range", "on track", "no change")  # as title.ON_PLAN


def sender(settings: Settings, company_name: str | None) -> str:
    """docs/09 (M11b decision A): every company sends from brief@<mail domain>, one verified
    domain, with "<Company> · Othor AI" as the display name; before a company exists,
    "Othor AI <hello@<mail domain>>". The name is quoted as needed, so it can't add an address."""
    from email.headerregistry import Address

    domain = settings.mail_from_domain
    if not company_name:
        return str(Address("Othor AI", "hello", domain))
    return str(Address(f"{company_name} · Othor AI", "brief", domain))


def _render(
    name: str, ctx: dict[str, Any], tz: str | None = None, currency: str | None = None
) -> tuple[str, str]:
    """`tz`: the zone times are shown in (fmt.clock): the company's today, the recipient's from
    v0.15. `currency`: the company's (M15.6), so amounts read ₹ or $."""
    with fmt.display_tz(tz), fmt.money_style(currency):
        html = env.get_template(f"{name}.html").render(**ctx)
        text = env.get_template(f"{name}.txt").render(**ctx)
    return html, text


def sign_in_code(
    *, to: str, code: str, company_name: str, slug: str | None, settings: Settings
) -> Message:
    ctx = {
        "code": fmt.code(code),
        "company_name": company_name,
        "instance": f"{slug}.{settings.base_domain}" if slug else settings.base_domain,
        "logo_cid": images.LOGO_CID,
        "preferences": settings.instance_url(slug, "/settings"),
    }
    html, text = _render("sign_in_code", ctx)
    return Message(
        to=to,
        subject=f"Your Othor AI sign-in code: {fmt.code(code)}",
        html=html,
        text=text,
        sender=sender(settings, company_name if slug else None),
        images=(images.logo(),),
    )


def two_step_reset(
    *, to: str, by: str, company_name: str, slug: str, required: bool, settings: Settings
) -> Message:
    """0.61: an admin reset this person's two-step sign-in (a lost phone). Names no key or code;
    says what happens at the next sign-in."""
    ctx = {
        "by": by,
        "company_name": company_name,
        "required": required,
        "instance": f"{slug}.{settings.base_domain}",
        "logo_cid": images.LOGO_CID,
        "preferences": settings.instance_url(slug, "/settings"),
    }
    html, text = _render("two_step_reset", ctx)
    return Message(
        to=to,
        subject=f"Your two-step sign-in for {company_name} was reset",
        html=html,
        text=text,
        sender=sender(settings, company_name),
        images=(images.logo(),),
    )


# --- the daily brief (8b, 8b1, 10q) -----------------------------------------------------------


@dataclass(frozen=True)
class BriefMail:
    """What a brief email needs, read from the stored issue and its run (no recomputation)."""

    company_name: str
    slug: str
    timezone: str
    brief_name: str
    date: dt.date
    body: dict[str, Any]
    words: dict[str, str]  # the shown prose: template, or the rewrite that passed the guard
    email_format: str  # simple · full
    run_number: int | None
    spec_version: int | None
    sources: list[str] = field(default_factory=list)  # "erp_db 02:03" · "sales_dw not read"
    owner_email: str | None = None
    # the brief's own weather and outlook, as its run stored them (v0.12 part 1c); None for a
    # run sealed before it
    weather: dict[str, Any] | None = None
    currency: str = "INR"  # the company's now (0.52), the one its words are shown in
    logo: bytes | None = None  # the company's logo (M15.7): the PNG we re-encoded, attached inline
    # What to do (Morning Brief 2.5, #110): the issue's actions, each with the sentence shown
    actions: list[dict[str, Any]] = field(default_factory=list)


def weather_ctx(w: dict[str, Any] | None, imgs: list[InlineImage]) -> dict[str, Any] | None:
    """The email header (v0.12 part 1c): the scene as an inline picture, the kicker and the line
    as text on the scene's panel colour; the outlook as four rows (icon, week, label, line) and
    the Ahead line. All read from the stored weather; each picture attached once."""
    from othor.briefs import weather

    if not weather.IN_BRIEFS or not w or w.get("scene") not in weather.SCENES:
        return None  # #62: hidden in briefs until v0.24
    s = weather.SCENES[w["scene"]]

    def attach(img: InlineImage) -> str:
        if all(x.cid != img.cid for x in imgs):
            imgs.append(img)
        return img.cid

    head = attach(images.weather_header(s.file))  # the header first, then the icons
    o = w.get("outlook") or {}
    weeks = [
        {
            "name": k["name"],
            "dates": k["dates"],
            "label": k["label"],
            "line": plain_line(k["line"]),
            "cid": attach(images.weather_icon(k["file"])),
            "worst": o.get("worst") == k["week"],
        }
        for k in o.get("weeks") or []
        if k.get("file")
    ]
    return {
        "cid": head,
        "width": images.HEADER[0],
        "height": images.HEADER[1],
        "icon": images.ICON,
        "alt": weather.alt(s.file),
        "kicker": f"Today · {s.label}".upper(),
        "line": plain_line(w["line"]),
        "panel": s.panel,
        "text": s.text,
        "weeks": weeks,
        "title": f"Ahead · next {N.count(len(weeks))} weeks" if weeks else "",
        "ahead": plain_line(o.get("ahead_line")) if weeks else None,
    }


def _legend(raw: str | None) -> list[dict[str, str]]:
    """Brief rules 18's Outside pair chart: its lines' names and colours for the legend above
    the picture (`finding_charts.legend`, the page's too); [] for any other chart."""
    if not raw:
        return []
    from othor.charts.svg import ROLE, SHADE
    from othor.engine.finding_charts import legend, shown

    return [
        {**k, "colour": SHADE if k["mark"] == "area" else ROLE.get(k["role"], ROLE["muted"])}
        for k in legend(shown(raw))
    ]


def sections_ctx(secs: list[dict[str, Any]], imgs: list[InlineImage]) -> list[dict[str, Any]]:
    """A plug-in's brief sections as stored, each item with the icon a plug-in gives it (an
    outside number's kind, style C, owner 26 Nov 2026) attached inline like the outlook's, looked
    up as the email is drawn (the stored issue is unchanged)."""
    from othor.core import lead_icons

    out = []
    for sec in secs:
        items = []
        for i in sec.get("items") or []:
            name = lead_icons.for_item(sec.get("key"), i)
            cid = None
            if name:
                try:
                    img = images.line_icon(name)
                except KeyError:  # not in the sprite: drawn without it
                    img = None
                if img is not None:
                    if all(x.cid != img.cid for x in imgs):
                        imgs.append(img)
                    cid = img.cid
            # 0.41 (brief rules 4): an Outside item's sparkline as a picture, 300 × 56; brief
            # rules 18: the pair chart (two named lines) at an item's size, its lines labelled
            raw = i.get("chart")
            keys = _legend(raw)
            pic: images.EmailChart | None
            if keys:  # named in a legend above it, as on the page
                from othor.engine.finding_charts import shown, without_region_labels

                pic = images.spec_png(without_region_labels(shown(raw)), images.ITEM, legend=True)
            else:
                pic = images.chart(raw, size=images.OUTSIDE, own=True)
            if pic is not None and all(x.cid != pic.cid for x in imgs):
                imgs.append(pic.image)
            items.append({**i, "icon_cid": cid, "img": pic, "legend": keys})
        out.append({**sec, "items": items, "icon": images.ICON})
    return out


def tz_label(tz: str, d: dt.date, at: str) -> str:
    hh, mm = (int(x) for x in at.split(":"))
    return dt.datetime.combine(d, dt.time(hh, mm), tzinfo=ZoneInfo(tz)).tzname() or tz


def since_text(body: dict[str, Any]) -> str:
    """'2 new · 1 worse · 1 open · 1 resolved' (8b1), only the counts that aren't zero: the
    issue's own since counts (`figures.since_line`, the brief page's line too; 0.48)."""
    from othor import figures

    return figures.since_line(body)


def more_text(body: dict[str, Any]) -> str:
    """'5 more in Sweep · 1 worse · 1 good news' from the issue's own counts (`figures.more_line`,
    the brief page's line too); empty for an issue made before brief rules 14."""
    from othor import figures

    tags = body.get("more")
    if not isinstance(tags, dict) or body.get("quiet"):
        return ""
    return figures.more_line(int(body.get("more_in_sweep") or 0), tags)


def stale_text(body: dict[str, Any]) -> str:
    tiles = [t for t in body.get("tiles") or [] if t.get("stale")]
    if not tiles:
        n = len(body.get("stale") or [])
        return f"{N.count(n)} number{'s' if n != 1 else ''} from a stale source" if n else ""
    named = ", ".join(f"{t['label']} {t['stale']}" for t in tiles)
    n = len(tiles)
    return f"{N.count(n)} number{'s' if n != 1 else ''} from a stale source: {named}"


def footer_text(m: BriefMail) -> str:
    # no run number and no rule copy in an email's plain copy (owner, 8 Dec 2026): the run and
    # how a number is made live in the app's provenance
    parts = [f"spec v{m.spec_version}" if m.spec_version else ""]
    parts.append("replayable" if m.run_number is not None else "")
    return " · ".join(x for x in parts if x)


# M15.7d (owner, 14 Nov 2026): what changed leads the subject; the date ends it, so each morning
# is its own email (Gmail threads equal subjects)
# the stored "Came back" is said "back again" (owner, 30 Nov 2026)
CHANGED = (("new", "New"), ("worse", "Worse"), ("back again", "Came back"))


def _changed(item: dict[str, Any]) -> str | None:
    tag = str(item.get("change") or "")
    return next((w for w, t in CHANGED if tag.startswith(t)), None)


def brief_subject(m: BriefMail) -> str:
    """The highest-ranked item that changed (New, Worse, Came back: tonight's tags, or a Weekly or
    Monthly issue's against its last issue), else "Still open · {top item}"; then the brief's name
    and the short date. A quiet day says so."""
    b = m.body
    when = fmt.date_short(m.date)
    if b.get("quiet"):
        tiles = b.get("tiles") or []
        plan = bool(tiles) and all(
            t["comparison"]["text"].startswith(ON_PLAN) and not t.get("stale") for t in tiles
        )
        # 0.47.2 (owner, 4 Dec 2026): "steady", as the brief says it since rules 10, never "on plan"
        return f"Quiet day{' · all steady' if plan else ''} · {m.brief_name} · {when}"
    items = b.get("items") or []
    lead = next((i for i in items if _changed(i)), None)
    if b.get("lead"):  # 0.51 (rules 13): the issue's lead, as its headline names it (#315)
        from othor import night_facts

        top = next((i for i in items if i.get("fingerprint") == b["lead"]), None)
        changed = top is not None and night_facts.tag_of(top.get("change")) in night_facts.CHANGED
        lead = top if changed else None
        items = [top] if top is not None and not changed else items
    if lead is not None:
        head = str(lead["title"])
    elif items:
        # 0.28.5: with how long it has been open, as the brief's title says ("Open · day 9")
        day = re.search(r"day (\d+)", str(items[0].get("change") or ""))
        head = f"Still open{', day ' + day.group(1) if day else ''} · {items[0]['title']}"
    else:
        head = m.words.get("title", "")
    return f"{head} · {m.brief_name} · {when}"


def brief_preheader(m: BriefMail) -> str:
    b = m.body
    ask = b.get("ask") or {}
    who = str(ask.get("to") or "").split(" ")[0]
    if b.get("quiet"):
        tiles = b.get("tiles") or []
        ok = sum(1 for t in tiles if t["comparison"]["text"].startswith(ON_PLAN))
        tail = f" · {N.count(ok)} of {N.count(len(tiles))} numbers steady" if tiles else ""
        held = len(b.get("still_open") or [])
        if held:  # owner, 21 Nov 2026: items from before are still open
            return f"Nothing new came up · {N.count(held)} still open" + tail
        return "Nothing significant came up" + tail
    # fixes 0.42.1: good news isn't a thing that needs you
    items = [i for i in b.get("items") or [] if i.get("reads") != "good_news"]
    n = len(items)
    noun = "thing needs" if n == 1 else "things need"
    if m.email_format == "full":
        noun = "item" if n == 1 else "items"
        head = f"{N.count(n)} {noun}"
    else:
        head = f"{N.count(n)} {noun} you"
    tags = [_changed(i) for i in items]
    moved = [f"{N.count(tags.count(w))} {w}" for w, _t in CHANGED if tags.count(w)]
    return " · ".join([*moved, head]) + (f" · ask {who} one question today" if who else "")


def brief_email(
    m: BriefMail, *, to: str, open_url: str, unsubscribe_url: str, settings: Settings
) -> Message:
    b = m.body
    kind = "quiet" if b.get("quiet") else ("full" if m.email_format == "full" else "simple")
    imgs: list[InlineImage] = [images.logo()]
    items = []
    for i in b.get("items") or []:
        img = None
        if kind == "simple":
            # 0.41 (owner, 26 Nov 2026): a forecast breach item's own chart, not a sparkline
            big = i.get("detector") == "forecast_breach" and i.get("chart")
            img = images.chart(i.get("chart"), size=images.ITEM if big else None, own=bool(big))
        if img is not None and all(x.cid != img.cid for x in imgs):
            imgs.append(img.image)
        state = fmt.state_word(i["state"], i.get("confidence")) or str(i["state"])
        items.append({**i, "img": img, "state_text": state})
    from othor.briefs.tiles import emphasis

    # the tile colour rule (M15.3): red only for a clear move, as on the brief page
    tiles = [
        {
            **t,
            "on_plan": t["comparison"]["text"].startswith(ON_PLAN),
            "role": {"clear": "negative", "edge": "neutral", "in": "muted"}.get(
                emphasis(t), t.get("role")
            ),
        }
        for t in b.get("tiles") or []
    ]
    # v0.19 (M19.4): What's ahead, each row's chart as a PNG
    from othor.briefs.ahead import weak

    ahead = []
    for r in b.get("ahead") or []:
        big = images.AHEAD_BESIDE_CARD if r.get("card") else None
        img = images.chart(r.get("chart"), ahead=True, size=big) if r.get("chart") else None
        # the forecast card's range bar (owner, 16 Nov 2026), as Big Picture's email draws it
        rng = None
        if r.get("card"):
            from othor.briefs.ahead import range_chart as range_spec

            rng = images.spec_png(range_spec(r["card"]), (236, 56))
        for x in (img, rng):
            if x is not None and all(y.cid != x.cid for y in imgs):
                imgs.append(x.image)
        # 0.42: no confidence word; a weak forecast's warning ends its sentence
        warn = weak(r) if r.get("says") else None
        ahead.append({**r, "img": img, "range_img": rng, "weak": warn})
    # brief rules 18 (0.61.0): "Also worth a look", each card's own chart in the simple email
    also = []
    for i in b.get("also_items") or []:
        img = images.chart(i.get("chart"), own=True) if kind == "simple" else None
        if img is not None and all(x.cid != img.cid for x in imgs):
            imgs.append(img.image)
        also.append({**i, "img": img})
    wx = weather_ctx(m.weather, imgs)
    sections = sections_ctx(b.get("sections") or [], imgs)
    subject = brief_subject(m)
    ctx = {
        "subject": subject,
        "preheader": brief_preheader(m),
        "company_name": m.company_name,
        "logo_cid": images.LOGO_CID,
        "brief_name": m.brief_name,
        "date_label": fmt.date_short(m.date),
        "date_long": f"{fmt.date_short(m.date)} {m.date.year}",
        "tz_label": tz_label(m.timezone, m.date, str(b.get("time") or "06:00")),
        "b": b,
        "words": m.words,
        # fixes 0.42.1: Needs attention, then Good news in its own group (0.40's good news)
        "items": [i for i in items if i.get("reads") != "good_news"],
        "good_news": [i for i in items if i.get("reads") == "good_news"],
        "actions": m.actions,
        "ahead": ahead,
        "ahead_note": b.get("ahead_note"),
        "tiles": tiles,
        "since": since_text(b),
        "since_word": since_word(b),
        # brief rules 14 (owner, 7 Dec 2026): what the brief leaves out, named when it matters
        "more": more_text(b),
        "sweep_url": settings.instance_url(m.slug, "/sweep"),
        "sources": m.sources,
        "stale_line": stale_text(b),
        "open_url": open_url,
        "unsubscribe_url": unsubscribe_url,
        "footer": footer_text(m),
        "wx": wx,
        "sections": sections,
        "also": also,
        "co_logo": images.company_logo(m.logo, imgs),
    }
    html, text = _render(f"brief_{kind}", ctx, m.timezone, m.currency)
    return Message(
        to=to,
        subject=subject,
        html=html,
        text=text,
        sender=sender(settings, m.company_name),
        reply_to=m.owner_email,
        headers={
            "List-Unsubscribe": f"<{unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        images=tuple(imgs),
    )


def close_code(*, to: str, code: str, company_name: str, slug: str, settings: Settings) -> Message:
    """M18.2: the code that confirms closing a company (purpose "close")."""
    subject = f"Your Othor AI code to delete {company_name}: {fmt.code(code)}"
    ctx = {
        "code": fmt.code(code),
        "company_name": company_name,
        "subject": subject,
        "preheader": "Expires in 10 minutes. Didn’t ask to delete it? Don’t share this code.",
        "instance": f"{slug}.{settings.base_domain}",
        "logo_cid": images.LOGO_CID,
        "preferences": settings.instance_url(slug, "/settings"),
        "support_email": settings.support_email,  # shown only when set (M20.2)
    }
    html, text = _render("close_code", ctx)
    return Message(
        to=to,
        subject=subject,
        html=html,
        text=text,
        sender=sender(settings, company_name),
        images=(images.logo(),),
    )


def company_closed(
    *, to: str, company_name: str, slug: str, purge_on: str, settings: Settings
) -> Message:
    """M18.2: to every member once the company is closed (the host no longer resolves)."""
    return owner_email(
        "company_closed",
        to=to,
        subject=f"[Othor AI] {company_name} is deleted",
        preheader=f"Runs and briefs have stopped. The data will be removed for good on {purge_on}.",
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Company deleted",
        lead=(
            f"{company_name} is deleted. Nightly runs and briefs have stopped, everyone has been "
            "signed out, and the sources' passwords and Google sign-ins are removed."
        ),
        after=f"Everything else will be removed for good on {purge_on}. {_restore_line(settings)}",
    )


def _continue_line(settings: Settings) -> str:
    # the Contact us form on the website when there is one (owner, 17 Nov 2026)
    if settings.public_site and settings.support_email:
        url = settings.instance_url(None, "/contact?topic=trial")
        return f"To continue with Othor AI, tell us at {url} or write to {settings.support_email}."
    if settings.support_email:
        return f"To continue with Othor AI, write to {settings.support_email}."
    return "To continue, ask whoever runs this Othor AI."


def trial_reminder(
    *, to: str, company_name: str, slug: str, ends_on: str, settings: Settings
) -> Message:
    """Open sign-up (owner, 16 Nov 2026): 3 days before a trial ends, to every member, once."""
    return owner_email(
        "company_closed",
        to=to,
        subject=f"[Othor AI] {company_name}'s free trial ends on {ends_on}",
        preheader=(
            f"{_continue_line(settings)} Download your data from Settings first if you want a copy."
        ),
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Trial ends in 3 days",
        lead=(
            f"{company_name}'s 14-day free trial ends on {ends_on}. Then nightly runs and briefs "
            "will stop and the company will be closed; its data will be removed for good 30 days "
            "later."
        ),
        after=(
            f"{_continue_line(settings)} To keep a copy of everything, download it from Settings "
            "› Your data before the trial ends."
        ),
    )


def trial_reminder_plans(
    *, to: str, company_name: str, slug: str, ends_on: str, trial_name: str, settings: Settings
) -> Message:
    """Plans (16 Dec 2026): 3 days before a trial ends, where the company then moves to Free."""
    from othor import plans

    see = settings.instance_url(slug, "/billing")
    return owner_email(
        "company_closed",
        to=to,
        subject=f"[Othor AI] {company_name}'s {trial_name} trial ends on {ends_on}",
        preheader=f"Then {company_name} moves to Free. Nothing is deleted.",
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Trial ends in 3 days",
        lead=(
            f"{company_name}'s free trial of {trial_name} ends on {ends_on}. Then it moves to "
            f"Free: Othor AI keeps watching your top {plans.FREE_NUMBERS} numbers for one person, "
            "and nothing is deleted."
        ),
        after=f"To keep every number and everyone on it, choose a plan at {see}.",
    )


def trial_ended_plans(
    *, to: str, company_name: str, slug: str, ended_on: str, trial_name: str, settings: Settings
) -> Message:
    """Plans (16 Dec 2026): the trial ended and the company is now on Free, nothing deleted."""
    from othor import plans

    see = settings.instance_url(slug, "/billing")
    return owner_email(
        "company_closed",
        to=to,
        subject=f"[Othor AI] {company_name} is now on Free",
        preheader=f"The {trial_name} trial ended on {ended_on}. Nothing is deleted.",
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Now on Free",
        lead=(
            f"{company_name}'s free trial of {trial_name} ended on {ended_on}, and it is now on "
            f"Free: Othor AI watches your top {plans.FREE_NUMBERS} numbers for one person. "
            "Nothing is deleted, and everything comes back when you choose a plan."
        ),
        after=f"See the plans at {see}.",
    )


def payment_failed(
    *, to: str, company_name: str, slug: str, plan_name: str, by: str, settings: Settings
) -> Message:
    """0.60 (Stripe): the last payment didn't go through; one email to the super admin. Stripe
    tries again; unpaid 7 days on, the company moves to Free, nothing deleted."""
    see = settings.instance_url(slug, "/billing#payment")
    return owner_email(
        "company_closed",
        to=to,
        subject=f"[Othor AI] Payment for {company_name} didn't go through",
        preheader=f"Update your card by {by} to stay on {plan_name}.",
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Payment didn't go through",
        lead=(
            f"The last payment for {company_name}'s {plan_name} plan didn't go through. "
            f"Stripe will try again. Update your card by {by} to stay on {plan_name}; after that "
            "the company moves to Free. Nothing is deleted."
        ),
        after=f"Update your card from Billing & plans: {see}",
    )


def trial_ended(
    *, to: str, company_name: str, slug: str, ended_on: str, purge_on: str, settings: Settings
) -> Message:
    """Open sign-up (owner, 16 Nov 2026): when a trial ends and the company is closed."""
    return owner_email(
        "company_closed",
        to=to,
        subject=f"[Othor AI] {company_name}'s free trial has ended",
        preheader=f"Runs and briefs have stopped. The data will be removed for good on {purge_on}.",
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Trial ended",
        lead=(
            f"{company_name}'s 14-day free trial ended on {ended_on}. Nightly runs and briefs "
            "have stopped, everyone has been signed out, and the sources' passwords and Google "
            "sign-ins are removed."
        ),
        after=f"Everything else will be removed for good on {purge_on}. {_continue_line(settings)}",
    )


# 0.58 (owner, 11 Dec 2026): the videos and pages the trial-started email links, on the website
# (`othor_site`: DEMO_VIDEOS ids and titles, tested.TITLE, the blog post's slug;
# tests/ui/mail/test_trial_started.py checks them against the site when it is installed)
TRIAL_VIDEOS = (
    ("overview", "Othor AI in 2 minutes", "every feature in one tour"),
    ("setup", "Setup", "connect a source and confirm your numbers"),
    ("morning-brief", "Morning Brief", "what it says and how sure each line is"),
)
SAMPLE_VIDEOS = (  # a sample needs no setup: the tour, the brief, and the Sweep behind it
    ("overview", "Othor AI in 2 minutes", "every feature in one tour"),
    ("morning-brief", "Morning Brief", "what it says and how sure each line is"),
    ("sweep", "Sweep", "every finding of the night, and why each one is there"),
)
TRIAL_READING = (
    ("/blog/how-othor-ai-works-in-five-minutes", "How Othor AI works, in five minutes"),
    ("/compare/tested", "We asked Claude, ChatGPT and Othor AI why revenue fell"),
)
# Open source (owner, 11 Dec 2026): the core can run on the company's own server
TRIAL_GITHUB = "https://github.com/othorai/othor-ai"
TRIAL_OPEN_SOURCE = (
    "The core of Othor AI is open source. Your team can read the code, or install it on your "
    "own server."
)


def _help_line(settings: Settings, topic: str = "trial") -> str:
    """Where to ask: the website's Contact us form and the support address on othor.ai, the
    support address alone, or whoever runs a self-hosted install."""
    if settings.public_site and settings.support_email:
        url = settings.instance_url(None, f"/contact?topic={topic}")
        return f"Questions? Write to {settings.support_email} or use {url}."
    if settings.support_email:
        return f"Questions? Write to {settings.support_email}."
    return "Questions? Ask whoever runs this Othor AI."


def trial_started(
    *,
    to: str,
    company_name: str,
    slug: str,
    ends_on: str,
    purge_on: str,
    days: int,
    settings: Settings,
) -> Message:
    """0.58: at sign-up, to the person who signed up, once: what Othor AI does, the trial's dates
    (computed: its end, and the removal 30 days on), where to start and what to watch or read."""

    def site(path: str) -> str:  # the website (the root host)
        return settings.instance_url(None, path)

    return owner_email(
        "trial_started",
        to=to,
        subject="[Othor AI] Your trial with Othor AI has started",
        preheader=f"{company_name}'s {days}-day free trial runs until {ends_on}.",
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Trial started",
        intro=(
            f"Welcome to Othor AI. Every night it reads the numbers of {company_name} and sends a "
            "Morning Brief: what changed, how sure it is, and who to ask."
        ),
        dates=(
            f"The {days}-day free trial runs until {ends_on}. Briefs stop then, and unless you "
            f"continue, the data is removed for good on {purge_on}."
        ),
        start=(
            "Sign in to connect a source or upload a report you already have, and confirm the "
            "numbers Othor AI drafts."
        ),
        sign_in=settings.instance_url(slug, "/login"),
        videos=[(t, why, site(f"/demo#{vid}")) for vid, t, why in TRIAL_VIDEOS],
        reading=[(t, site(path)) for path, t in TRIAL_READING],
        open_source=TRIAL_OPEN_SOURCE if settings.public_site else None,
        github=TRIAL_GITHUB,
        data_line="You can download a full copy of your data any time from Settings › Your data.",
        help_line=_help_line(settings),
        support_email=settings.support_email,
        contact_url=(
            site("/contact?topic=trial")
            if settings.public_site and settings.support_email
            else None
        ),
    )


def sample_ready(
    *,
    to: str,
    company_name: str,
    kind: str,
    place: str,
    reads: str,
    slug: str,
    ends_on: str,
    days: int,
    settings: Settings,
) -> Message:
    """0.58: when a visitor's sample copy is ready, to them, once: what the sample company is, what
    Othor AI does with it, the copy's computed close date, where to start, and how to set up their
    own company. The trial-started email's layout, in the sample's words."""

    def site(path: str) -> str:  # the website (the root host)
        return settings.instance_url(None, path)

    return owner_email(
        "trial_started",
        to=to,
        subject=f"[Othor AI] Your sample company is ready: {company_name}",
        preheader=f"Explore {company_name} for {days} days, until {ends_on}.",
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Sample ready",
        intro=(
            f"Welcome to Othor AI. You're exploring {company_name}, {kind} {place}. It's an "
            f"invented company with a full set of numbers. Every night Othor AI reads {reads} "
            "and writes a Morning Brief: what changed, how sure it is, and who to ask."
        ),
        dates=(
            f"Your copy stays open for {days} days, until {ends_on}. From tomorrow morning its "
            "brief also comes to you by email. When the copy closes, it is removed."
        ),
        start=(
            "Sign in and open this morning's brief, then follow one finding to the numbers behind "
            "it. When you want to see your own numbers, choose Set up your own company: it takes "
            "two minutes, and your free trial starts then."
        ),
        sign_in=settings.instance_url(slug, "/login"),
        videos=[(t, why, site(f"/demo#{vid}")) for vid, t, why in SAMPLE_VIDEOS],
        reading=[(t, site(path)) for path, t in TRIAL_READING],
        open_source=TRIAL_OPEN_SOURCE if settings.public_site else None,
        github=TRIAL_GITHUB,
        data_line="Everything in the sample is invented: no real company's data is in it.",
        help_line=_help_line(settings, "other"),
        support_email=settings.support_email,
        contact_url=(
            site("/contact?topic=other")
            if settings.public_site and settings.support_email
            else None
        ),
    )


def _restore_line(settings: Settings) -> str:
    """Who restores a deleted company: the install's support address (othor.ai sets its own),
    or the person who runs a self-hosted install (M20.5)."""
    if settings.support_email:
        return f"To restore it before then, write to {settings.support_email}."
    return "To restore it before then, ask whoever runs this Othor AI."


def purge_reminder(
    *, to: str, company_name: str, slug: str, purge_on: str, settings: Settings
) -> Message:
    """M18.3: 7 days before a deleted company's data is removed for good."""
    return owner_email(
        "purge_reminder",
        to=to,
        subject=f"[Othor AI] {company_name} will be removed for good on {purge_on}",
        preheader=_restore_line(settings),
        company_name=company_name,
        slug=slug,
        settings=settings,
        kicker="Removed for good in 7 days",
        lead=(
            f"{company_name} was deleted. On {purge_on} its data will be removed for good: the "
            "Business Model, briefs, findings, history and every file. After that, it can’t be "
            "undone."
        ),
        after=_restore_line(settings),
    )


# --- owner emails (8c, 8d, 8e) ----------------------------------------------------------------


def owner_email(
    name: str,
    *,
    to: str,
    subject: str,
    preheader: str,
    company_name: str,
    slug: str,
    settings: Settings,
    **ctx: Any,
) -> Message:
    """An email to the owner: the owner footer ("Sent by your Othor AI instance at …")."""
    full = {
        **ctx,
        "subject": subject,
        "preheader": preheader,
        "company_name": company_name,
        "logo_cid": images.LOGO_CID,
        "instance": f"{slug}.{settings.base_domain}",
        "preferences": settings.instance_url(slug, "/settings"),
    }
    html, text = _render(name, full)
    return Message(
        to=to,
        subject=subject,
        html=html,
        text=text,
        sender=sender(settings, company_name),
        images=(images.logo(),),
    )


# --- a request for access (M11d part C) -------------------------------------------------------


def access_request(
    *,
    to: str,
    name: str,
    email: str,
    company: str,
    message: str | None,
    settings: Settings,
    team_size: str | None = None,
    runs_today: str | None = None,
    topic: str = "sales",
    extra: tuple[str, ...] = (),
) -> Message:
    """A Contact us message, to Othor AI's support address (owner, 17 Nov 2026; Request access
    before): who wrote, from which company, the topic and what they said. Reply-To is the
    sender, so answering goes straight back to them. `extra`: lines the app adds (the company's
    address, its trial)."""
    from html import escape

    from othor.core.contact import SUBJECTS, TOPICS

    # a message with no topic from a link says where it came from (owner, 30 Nov 2026), not
    # "About: Something else"
    about = (
        "From: Website contact form"
        if topic == "other"
        else f"About: {dict(TOPICS).get(topic, topic)}"
    )
    lines = [
        about,
        f"Name: {name or '(not given)'}",
        f"Email: {email}",
        f"Company: {company or '(not given)'}",
        *([f"People who work there: {team_size}"] if team_size else []),
        *([f"What they run today: {runs_today}"] if runs_today else []),
        *extra,
        "",
        message or "(no message)",
    ]
    text = "A message to Othor AI.\n\n" + "\n".join(lines) + "\n"
    html = "<p>A message to Othor AI.</p>" + "".join(
        f"<p>{escape(line)}</p>" for line in lines if line
    )
    return Message(
        to=to,
        subject=f"{SUBJECTS.get(topic, 'Contact')}: {company or email.split('@')[-1]}",
        html=html,
        text=text,
        sender=sender(settings, None),
        reply_to=email,
    )


def contact_started(*, to: str, email: str, topic: str, settings: Settings) -> Message:
    """Somebody gave their email at the first step of the website's form (owner, 1 Jan 2027), to
    Othor AI's support address at once: the message follows when they finish the second step."""
    from html import escape

    from othor.core.contact import SUBJECTS, TOPICS

    lines = [
        f"Email: {email}",
        f"What they need: {dict(TOPICS).get(topic, topic)}",
        "They are on the second step now. If they finish it, their message comes in its own email.",
    ]
    return Message(
        to=to,
        subject=f"Contact form started: {email.split('@')[-1]} ({SUBJECTS.get(topic, 'Contact')})",
        html="".join(f"<p>{escape(line)}</p>" for line in lines),
        text="\n".join(lines) + "\n",
        sender=sender(settings, None),
        reply_to=email,
    )


def connector_request(
    *,
    to: str,
    company: str,
    requester: str,
    system: str,
    version: str | None,
    wants: str | None,
    reach: str | None,
    settings: Settings,
) -> Message:
    """To Othor AI's support address (M15.4): which company asked for which connector, and how
    they reach it today. Reply-To is the owner who asked."""
    from html import escape

    lines = [
        f"Company: {company}",
        f"Asked by: {requester}",
        f"System: {system}",
        f"Version: {version or '(not given)'}",
        f"How they reach it today: {reach or '(not given)'}",
        "",
        f"What they want from it: {wants or '(not given)'}",
    ]
    text = "A request for a connector.\n\n" + "\n".join(lines) + "\n"
    html = "<p>A request for a connector.</p>" + "".join(
        f"<p>{escape(line)}</p>" for line in lines if line
    )
    return Message(
        to=to,
        subject=f"Connector request: {system} · {company}",
        html=html,
        text=text,
        sender=sender(settings, None),
        reply_to=requester,
    )


def big_picture_email(
    r: dict[str, Any], *, to: str, company_name: str, slug: str, settings: Settings
) -> Message:
    """v0.19 (M19.5): the stored Big Picture report, sent to the owner who asked, in the panel's
    layout (owner, 15 Nov 2026): the summary, the tiles, a card per finding with its chart, the
    money at stake, the actions, the forecasts with their range bars. No model call."""
    from othor.briefs.big_picture import plain

    imgs = [images.logo()]

    def add(img: images.EmailChart) -> images.EmailChart:
        if all(i.cid != img.cid for i in imgs):
            imgs.append(img.image)
        return img

    charts = {
        c["fact"]: add(images.spec_png(c["spec"], (552, 166), legend=True))
        for c in r.get("findings") or []
        if c.get("spec") is not None
    }
    ranges = [add(images.spec_png(c["range"], (300, 64))) for c in r.get("forecasts") or []]
    one = plain(r.get("one_line"))
    subject = f"Big Picture · {company_name}"
    base = settings.instance_url(slug, "")
    ctx = {
        "r": r,
        "plain": plain,
        "charts": charts,
        "ranges": ranges,
        "subject": subject,
        "preheader": one[:140],
        "company_name": company_name,
        "logo_cid": images.LOGO_CID,
        "instance": f"{slug}.{settings.base_domain}",
        "preferences": settings.instance_url(slug, "/settings"),
        "open_url": settings.instance_url(slug, "/big-picture"),
        "base": base,
    }
    html, text = _render("big_picture", ctx)
    return Message(
        to=to,
        subject=subject,
        html=html,
        text=text,
        sender=sender(settings, company_name),
        images=tuple(imgs),
    )
