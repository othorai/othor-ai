# SPDX-License-Identifier: Apache-2.0
"""Jinja2 environment shared by pages and HTMX partials: autoescape on, one formatter, charts
rendered from ChartSpec only (never drawn in a template)."""

from __future__ import annotations

import functools
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from fastapi.templating import Jinja2Templates
from jinja2 import ChoiceLoader, FileSystemLoader, pass_context
from jinja2.utils import LRUCache
from markupsafe import Markup

from othor.charts.spec import ChartSpec
from othor.charts.svg import render_svg
from othor.connectors import kinds
from othor.core import contact, features, fmt, lead_icons, numbers
from othor.web.ui import ui

HERE = Path(__file__).resolve().parent


def _goal_tag(tone: str | None, wide: bool = False) -> str:
    from othor.briefs.values import goal_tag

    return goal_tag(tone, bool(wide))


def _figure(unit: str | None, value: Any, kind: str = "level", **kw: Any) -> str:
    from othor.briefs.values import figure

    return figure(unit, value, kind, **kw)


templates = Jinja2Templates(directory=str(HERE / "templates"))
# Jinja keeps 400 compiled templates by default; the app, its plug-ins and the website passed that
# at 0.58 (435 on 18 Dec 2026), so the start-up warm-up pushed Home's own templates out and blog
# traffic kept doing so. A cache well above the count keeps every compiled template; the guard
# `tests/guards/test_template_cache.py` fails when the count nears it (0.61, speed).
TEMPLATE_CACHE_SIZE = 2000
templates.env.cache = LRUCache(TEMPLATE_CACHE_SIZE)
templates.env.globals["fmt"] = fmt
numbers.install(templates.env)  # 0.52: figures print as typed values (`N.x(v) | show`)
# a metric's figure in its unit, the one formatter (0.48): figure(unit, value, kind)
templates.env.globals["figure"] = _figure
# a goal's tag by its tone, the one word (#319): goal_tag(tone, wide)
templates.env.globals["goal_tag"] = lambda tone, wide=False: _goal_tag(tone, wide)
# the install's outward links (M20.2); create_app sets them from the settings
templates.env.globals["install"] = {
    "help_url": "https://othor.ai",
    "legal_url": "",
    "support_email": "",
    "contact_url": "",
    "trial_days": 0,
}
templates.env.globals["features"] = features
# Contact us (owner, 17 Nov 2026): its topics and team sizes, one list for the site and the app
templates.env.globals["contact"] = {
    "topics": contact.TOPICS,
    "sizes": contact.TEAM_SIZES,
    "heard": contact.HEARD,
}
# a plug-in's icon before a name (External Signals' outside numbers, owner 26 Nov 2026):
# looked up as the page is drawn, never stored
templates.env.globals["item_icon"] = lead_icons.for_item


@pass_context
def item_actions(ctx: Any, sections: list[dict[str, Any]]) -> dict[str, Any]:
    """A plug-in's actions on its brief section items (preview: Stop tracking), for an admin."""
    from othor.core import item_actions as ia

    return ia.for_sections(ctx.get("request"), ctx.get("company"), sections)


templates.env.globals["item_actions"] = item_actions
templates.env.globals["finding_icon"] = lead_icons.for_finding
# a source kind's tile letters and name (C1: nine kinds, a plug-in's too), and the database
# kinds with a Schemas panel
templates.env.globals["kind_tiles"] = kinds.ByKind("short")
templates.env.globals["kind_names"] = kinds.ByKind("label")


class _SchemaKinds:
    def __contains__(self, kind: object) -> bool:
        return kind in kinds.schema_kinds()


templates.env.globals["schema_kinds"] = _SchemaKinds()


def chart(
    spec: ChartSpec,
    width: int = 400,
    height: int = 160,
    legend: bool = False,
    compact: bool = False,
) -> Markup:
    """`legend`: the series names go in a legend the page draws above (Big Picture, M19.5);
    `compact`: drawn for a list row, its axis titles off (Sweep's findings, 0.61.0)."""
    return Markup(render_svg(spec, (width, height), legend=legend, compact_row=compact))  # noqa: S704 - our own SVG


templates.env.globals["chart"] = chart


def funnel_step(spec: ChartSpec, i: int) -> Markup:
    """One step of a funnel chart, drawn to fill its box (the Detailed Sweep report, 0.61.0)."""
    from othor.charts.svg import funnel_step as step

    return Markup(step(spec, i))  # noqa: S704 - our own SVG


templates.env.globals["funnel_step"] = funnel_step


def chart_of(d: dict[str, Any] | None, width: int = 400, height: int = 160) -> Markup:
    """A chart a view built as a ChartSpec dict (the dashboard's board, 0.29), drawn."""
    if not d:
        return Markup("")
    return chart(ChartSpec.from_dict(d), width, height)


templates.env.globals["chart_of"] = chart_of


def stored_chart(text: str, width: int = 400, height: int = 160, legend: bool = False) -> Markup:
    """A chart stored in an issue body as canonical JSON (finding_charts.dump), drawn."""
    from othor.engine.finding_charts import shown as load

    spec = load(text)
    if legend:  # a shaded stretch is named in the legend above (chart_legend), not on the chart
        from othor.engine.finding_charts import without_region_labels

        spec = without_region_labels(spec)
    return chart(spec, width, height, legend=legend)


def chart_legend(text: str) -> list[dict[str, str]]:
    """A stored line chart's lines, named for the legend above it (`finding_charts.legend`, the
    email's too); [] for any other chart (drawn as before)."""
    from othor.engine.finding_charts import legend, shown

    return legend(shown(text))


templates.env.globals["chart_legend"] = chart_legend


templates.env.globals["stored_chart"] = stored_chart


def forecast_range(card: dict[str, object], width: int = 304, height: int = 64) -> Markup:
    """A forecast card's range bar (Big Picture's, and What's ahead's from 16 Nov 2026), drawn
    from the card's computed positions."""
    from othor.briefs.ahead import range_chart as range_spec

    return chart(range_spec(card), width, height)


templates.env.globals["forecast_range"] = forecast_range


def ahead_weak(row: dict[str, Any]) -> str | None:
    """What's ahead (0.42): the plain warning a weak forecast's sentence ends with, or None."""
    from othor.briefs.ahead import weak

    return weak(row)


def ahead_about(row: dict[str, Any]) -> list[tuple[str, str]]:
    """What's ahead (0.42): what a row's (i) holds, label and line each."""
    from othor.briefs.ahead import about

    return about(row)


def ahead_about_why(row: dict[str, Any]) -> list[tuple[str, str]]:
    """What's ahead (brief rules 20, #327): what a number with no forecast holds behind its (i)."""
    from othor.briefs.ahead import about_why

    return about_why(row)


templates.env.globals["ahead_weak"] = ahead_weak
templates.env.globals["ahead_about"] = ahead_about
templates.env.globals["ahead_about_why"] = ahead_about_why

# --- plug-ins (M20.1, v0.20) ----------------------------------------------------------------------


def use_plugins(dirs: list[Path]) -> None:
    """Plug-in template folders after the core's: a plug-in can't replace a core template."""
    templates.env.loader = ChoiceLoader(
        [FileSystemLoader(str(HERE / "templates")), *(FileSystemLoader(str(d)) for d in dirs)]
    )


# a core item whose icon isn't named after its key (What to do, #110)
NAV_ICONS = {
    "action-plan": "flag",
    "audit": "clock",
    "ask": "chat",
}  # owner, 22 Nov 2026 (was check); 0.35
# side-menu items hidden for now (desktop and phone menus); their pages still work. Owner, 1 Dec
# 2026 (0.43.1): Ask Othor AI leaves the side menu until the chat redesign (0.43.2); /ask and the
# top bar's Ask Othor AI stay. Remove "ask" here to bring it back.
NAV_HIDDEN = frozenset({"ask"})


@pass_context
def nav_items(
    ctx: Any, group: str, core: list[tuple[str, str, str]]
) -> list[tuple[str, str, str, str, str | None, int]]:
    """A side-menu group: the core's items (key, label, href; the icon is the key), with each
    plug-in item after the core item it names, or at the group's end (owner, 16 Nov 2026:
    enterprise items sit in the company group, above Setup). The last field is the item's
    badge count (a plug-in's `NavItem.badge`, Advanced Intelligence Phase 0; 0 = none)."""
    from othor.core import plugins

    out: list[tuple[str, str, str, str, str | None, int]] = [
        (k, label, href, NAV_ICONS.get(k, k), None, 0)
        for k, label, href in core
        if k not in NAV_HIDDEN
    ]
    # Forecasts 1.0 (21 Nov 2026): an item may follow another plug-in's item (Discover after Look
    # back), so items wait until what they follow is placed; two after the same item keep the
    # plug-ins' order (Forecasts, then Look back, after Summary). What never appears goes last.
    anchor: dict[str, str | None] = {}
    pending = list(plugins.nav(group))
    # 0.47: an item marked `first` opens its group, above everything else (in plug-in order)
    tops = [n for n in pending if n.first]
    pending = [n for n in pending if not n.first]
    for i, n in enumerate(tops):
        out.insert(i, (n.key, n.label, n.href, n.icon, n.tag, _badge(ctx, n)))
        anchor[n.key] = None
    while pending:
        placed = False
        for n in list(pending):
            keys = [x[0] for x in out]
            if n.after is not None and n.after not in keys:
                continue
            at = keys.index(n.after) + 1 if n.after is not None else len(out)
            while at < len(out) and n.after is not None and anchor.get(out[at][0]) == n.after:
                at += 1
            out.insert(at, (n.key, n.label, n.href, n.icon, n.tag, _badge(ctx, n)))
            anchor[n.key] = n.after
            pending.remove(n)
            placed = True
        if not placed:
            out += [(n.key, n.label, n.href, n.icon, n.tag, _badge(ctx, n)) for n in pending]
            break
    user = ctx.get("user")
    out = _plan_menu(ctx, group, out, getattr(user, "is_member", False))
    if getattr(user, "is_member", False):  # Members 2.0: a member's menu (othor.web.member.NAV)
        from othor.web import member

        keys = set(member.NAV)
        if not (getattr(user, "scope", None) or {}).get("can_suggest", True):
            keys.discard("ontology")
        out = [x for x in out if x[0] in keys]
    return out


def _plan_menu(
    ctx: Any, group: str, out: list[tuple[str, str, str, str, str | None, int]], member: bool
) -> list[tuple[str, str, str, str, str | None, int]]:
    """Plans (othor.plans, 16 Dec 2026), where billing is on: an item whose feature the plan
    doesn't include carries its plan's tag ("Growth"), and a member doesn't see it; Billing &
    plans sits below Settings for the super admin and admins."""
    from othor import plans
    from othor.core import plugins

    request, company = ctx.get("request"), ctx.get("company")
    if request is None or company is None:
        return out
    from othor.web.context import services

    settings = services(request).settings
    if not plans.billing_on(settings):
        return out
    feature = {n.key: n.feature for n in plugins.nav(group) if n.feature}
    shown = []
    for item in out:
        f = feature.get(item[0])
        if f and not plans.allows(company, f, settings):
            if member:
                continue
            item = (*item[:4], "plan:" + plans.PLAN_WORDS[plans.first_plan(f)], item[5])
        shown.append(item)
    if group == "setup" and not member:
        at = next((i + 1 for i, x in enumerate(shown) if x[0] == "settings"), len(shown))
        shown.insert(at, ("billing", "Billing & plans", "/billing", "file", None, 0))
    return shown


def _badge(ctx: Any, n: Any) -> int:
    """A plug-in item's count, from its own query; any failure shows no badge."""
    if n.badge is None:
        return 0
    company, request = ctx.get("company"), ctx.get("request")
    if company is None or request is None or getattr(company, "id", None) is None:
        return 0
    try:
        from othor.core.tenancy import tenant_scope
        from othor.web.context import services

        with services(request).sf() as s, tenant_scope(company.id):
            return max(int(n.badge(s, company) or 0), 0)
    except Exception:
        import logging

        logging.getLogger("othor.plugins").exception("nav badge %s failed", n.key)
        return 0


@pass_context
def slot(ctx: Any, name: str) -> Markup:
    """A named place inside an open feature that a plug-in may fill (`Fragment`); empty when
    none does, so a page without plug-ins is byte-for-byte as before."""
    from othor.core import plugins

    parts = []
    for f in plugins.fragments(name):
        extra = f.context(ctx) if f.context is not None else {}
        if extra is None:
            continue
        parts.append(templates.env.get_template(f.template).render({**ctx.get_all(), **extra}))
    return Markup("".join(parts))  # noqa: S704 - our templates, autoescaped


CARDS_MAX = 3  # Home's Suggested by Othor AI: one row of the brief-card grid
ALL_MAX = 12  # every card "See all" opens in place (Home review #11)


@pass_context
def slot_cards(
    ctx: Any, name: str, limit: int = CARDS_MAX, lead: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """A slot that plug-ins fill with cards (Home's Suggested by Othor AI, 20 Nov 2026). Each
    fragment's context gives `items` (newest first), `total` and `more` ({label, short, href}),
    and may give a `toast` ({text, action, label}: what an action just did, with its Undo); its
    template draws one card from `item`. The cards are interleaved across plug-ins, in load order,
    up to `limit`; a plug-in with more than it got shows its `more` link. None when nothing is
    offered and nothing was just done (the section is hidden); the core knows no plug-in.

    `lead`: the core's own card, first (#76: the top number suggested for the company's size,
    {item, toast}, drawn by components/size_card.html)."""
    from othor.core import plugins

    groups: list[tuple[Any, dict[str, Any]]] = []
    if lead and (lead.get("item") or lead.get("toast")):
        groups.append(
            (
                plugins.Fragment(name, "components/size_card.html"),
                {
                    "items": [lead["item"]] if lead.get("item") else [],
                    "total": 1 if lead.get("item") else 0,
                    **({"toast": lead["toast"]} if lead.get("toast") else {}),
                },
            )
        )
    for f in plugins.fragments(name):
        try:
            extra = f.context(ctx) if f.context is not None else None
        except Exception:  # a plug-in's suggestions never break the page
            import logging

            logging.getLogger("othor.plugins").exception("cards for %s failed", name)
            extra = None
        if extra:
            groups.append((f, extra))
    picked: list[list[Any]] = [[] for _ in groups]
    cards: list[Markup] = []
    depth = 0
    # Home review #11 (owner, 7 Dec 2026): "See all" opens the rest in place, under the first
    # row; every offered card is drawn (up to ALL_MAX), the first `limit` shown at once
    cap = max(limit, ALL_MAX)
    while len(cards) < cap and any(depth < len(g.get("items") or []) for _, g in groups):
        for i, (f, g) in enumerate(groups):
            items = g.get("items") or []
            if depth < len(items) and len(cards) < cap:
                picked[i].append(items[depth])
                cards.append(
                    Markup(  # noqa: S704 - our templates, autoescaped
                        templates.env.get_template(f.template).render(
                            {**ctx.get_all(), **g, "item": items[depth]}
                        )
                    )
                )
        depth += 1
    more = [
        g["more"]
        for i, (_, g) in enumerate(groups)
        if g.get("more") and int(g.get("total") or 0) > len(picked[i])
    ]
    toasts = [g["toast"] for _, g in groups if g.get("toast")]
    count = sum(int(g.get("total") or 0) for _, g in groups)
    if not cards and not toasts:
        return None
    return {
        "cards": cards[:limit],
        "rest": cards[limit:],
        "count": count,
        "more": more,
        "toasts": toasts,
    }


# Each side-menu page's one-line description under its title (owner, #108, 21 Nov 2026), by its
# nav key; a plug-in's pages carry their own.
PAGE_LEDES = {
    "home": "What needs you today, and what Othor AI suggests next.",
    "action-plan": "What Othor AI suggests you do about today’s briefs, the most important first.",
    "brief": "The few things that matter each morning, how sure Othor AI is, and who to ask.",
    "sweep": (
        "Looks across your numbers and their breakdowns every night, for what no single report "
        "shows."
    ),
    "ontology": "How Othor AI understands your business, and how complete it is.",
    "sources": "Where your numbers come from, and how fresh each source is.",
    "usage": "What Othor AI’s drafting and wording used this month.",
    "audit": "Who did what in Othor AI, and when. Newest first.",
    "settings": (
        "Your company, the model Othor AI writes with, charts, delivery, sign-in security and "
        "your data."
    ),
}

templates.env.globals["page_ledes"] = PAGE_LEDES
templates.env.globals["nav_items"] = nav_items
templates.env.globals["slot"] = slot


def finding_links(detector: str | None = None) -> list[tuple[str, str]]:
    """(tab key, words) for each plug-in finding tab offered as a link on Sweep's rows and the
    brief's items (0.45: Data Spy's "Why?"); none without the plug-in. `detector`: the finding's,
    so a tab with nothing for it offers no link (#468)."""
    from othor.core import plugins

    return [(t.key, t.link) for t in plugins.finding_tabs() if t.link and t.shows(detector)]


templates.env.globals["finding_links"] = finding_links


# the request being drawn and its company (set by routes.auth.page): a global called from a macro
# imported without context still finds them (0.47)
CURRENT: ContextVar[tuple[Any, Any]] = ContextVar("othor_current_request", default=(None, None))


@pass_context
def finding_chip(ctx: Any, fp: str) -> tuple[str, str, str] | None:
    """(tab key, words, the link it replaces) when a plug-in shows a chip for this finding instead
    of a link (0.47: Data Spy's "Case open" in place of "Why?"); None otherwise. Each plug-in's
    chips are asked once per request; any failure shows the link as before."""
    from othor.core import plugins

    tabs = [t for t in plugins.finding_tabs() if t.chips is not None]
    request, company = CURRENT.get()
    company, request = ctx.get("company") or company, ctx.get("request") or request
    if not tabs or not fp or company is None or request is None:
        return None
    cache = getattr(request.state, "finding_chips", None)
    if cache is None:
        cache = {}
        try:
            from othor.core.tenancy import tenant_scope
            from othor.web.context import services

            with services(request).sf() as s, tenant_scope(company.id):
                for t in tabs:
                    for f, words in (t.chips(s) if t.chips else {}).items():
                        cache.setdefault(f, (t.key, words, t.replaces))
        except Exception:
            import logging

            logging.getLogger("othor.plugins").exception("finding chips failed")
            cache = {}
        request.state.finding_chips = cache
    got: tuple[str, str, str] | None = cache.get(fp)
    return got


templates.env.globals["finding_chip"] = finding_chip
templates.env.globals["slot_cards"] = slot_cards

MANIFEST = HERE / "static" / "css" / "manifest.json"
_manifest: dict[str, object] = {"mtime": None, "map": {}}


def asset(name: str) -> str:
    """The built file for a logical asset name (`app.css` → `/static/css/app.<sha8>.css`), from
    the manifest written by scripts/build_css.py. Re-read when the manifest changes (dev)."""
    import json

    if not name.endswith(".css"):  # a vendored file: cache-busted by its pinned SHA-256
        return _vendored(name)
    try:
        mtime = MANIFEST.stat().st_mtime
    except OSError:
        return f"/static/css/{name}"  # not built: `make css`
    if _manifest["mtime"] != mtime:
        _manifest["map"] = json.loads(MANIFEST.read_text())
        _manifest["mtime"] = mtime
    table: dict[str, str] = _manifest["map"]  # type: ignore[assignment]
    return "/static/" + table.get(name, f"css/{name}")


@functools.cache
def _vendored(name: str) -> str:
    import json

    pinned = json.loads((HERE / "static" / "MANIFEST.json").read_text()).get(name, {})
    sha = str(pinned.get("sha256", ""))[:8]
    return f"/static/{name}" + (f"?v={sha}" if sha else "")


# Static files by content (site speed, 8 Dec 2026): `static_url("/static/js/othor.js")` →
# "/static/js/othor.js?v=<sha8>", the first 8 hex of the file's SHA-256. A URL carrying the
# file's own hash is cached for a year (web/app.py HashedStatic); a new file is a new URL.
# The folders behind each URL prefix: the core's, then each plug-in's (registered on mount).
STATIC_ROOTS: list[tuple[str, Path]] = [("/static/", HERE / "static")]
_sha8: dict[tuple[str, int, int], str] = {}


def register_static(prefix: str, folder: Path) -> None:
    """A plug-in's static folder under `prefix` (longest prefix wins)."""
    prefix = prefix.rstrip("/") + "/"
    STATIC_ROOTS[:] = sorted(
        [r for r in STATIC_ROOTS if r[0] != prefix] + [(prefix, folder)], key=lambda r: -len(r[0])
    )


def file_sha8(path: Path) -> str:
    """The first 8 hex of a file's SHA-256, re-read only when the file changes."""
    import hashlib

    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    got = _sha8.get(key)
    if got is None:
        got = hashlib.sha256(path.read_bytes()).hexdigest()[:8]
        _sha8[key] = got
    return got


def static_file(url: str) -> Path | None:
    """The file behind a /static URL (no query), or None; never outside its folder."""
    for prefix, folder in STATIC_ROOTS:
        if url.startswith(prefix):
            rel = url[len(prefix) :]
            if not rel or ".." in rel.split("/"):
                return None
            path = folder / rel
            return path if path.is_file() else None
    return None


def v(url: str) -> str:
    """A static URL with its content hash (`?v=<sha8>`); unchanged when there is no such file."""
    path = static_file(url.split("?", 1)[0])
    if path is None:
        return url
    return f"{url.split('?', 1)[0]}?v={file_sha8(path)}"


templates.env.globals["asset"] = asset
# named static_url in templates: a page context may hold its own `v` (the visitors page does)
templates.env.globals["static_url"] = v
templates.env.globals["ui"] = ui


def _mark(text: str, q: str) -> Markup:
    """Highlight a search term (2kd), escaping everything else."""
    import re

    if not q:
        return Markup.escape(text)
    parts = re.split(f"({re.escape(q)})", text, flags=re.IGNORECASE)
    return Markup("").join(
        Markup("<mark>{}</mark>").format(p) if p.lower() == q.lower() else Markup.escape(p)
        for p in parts
    )


templates.env.filters["mark"] = _mark


def _prose(text: str) -> Markup:
    """An Othor AI answer as formatted text (0.28.4, owner 19 Nov 2026): paragraphs at blank
    lines, **bold**, and lines starting "- " as a list. Everything is escaped first; nothing else
    a model writes becomes markup (no links, no HTML)."""
    import re

    out: list[Markup] = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue

        def inline(s: str) -> Markup:
            parts = re.split(r"\*\*(.+?)\*\*", s)  # odd parts were in **bold**
            return Markup("").join(
                Markup("<b>{}</b>").format(p) if i % 2 else Markup.escape(p)
                for i, p in enumerate(parts)
            )

        if all(ln.startswith(("- ", "• ")) for ln in lines):
            items = Markup("").join(Markup("<li>{}</li>").format(inline(ln[2:])) for ln in lines)
            out.append(Markup("<ul>{}</ul>").format(items))
        else:
            out.append(Markup("<p>{}</p>").format(inline(" ".join(lines))))
    return Markup("").join(out)


templates.env.filters["prose"] = _prose


def _chat_turn(proposal: Any, message_id: Any = None) -> Any:
    """Chat 2.0 (0.43): a stored guided turn as components/chat_cards.html draws it."""
    from othor.web import chat_cards_view

    return chat_cards_view.turn(dict(proposal or {}), message_id)


templates.env.globals["chat_turn_view"] = _chat_turn
# a sentence that opens with a computed name (#175): "small had the most …" → "Small had …"
templates.env.filters["upper_first"] = fmt.upper_first


def _brief_from(frm: Any) -> str:
    from othor.briefs.drafts import from_label

    return from_label(frm)


templates.env.globals["brief_from"] = _brief_from  # a suggested brief's From, today's names


def _unit_words(value: Any) -> str:
    """A computed figure with its short day unit written out (0.43.3: "45.6 d" → "45.6 days");
    the one formatter's rule (`values.day_words`)."""
    from othor.briefs.values import day_words

    return day_words(value)


templates.env.filters["unit_words"] = _unit_words


# the website's `fill` and `site_links` filters moved with it into the othor_site plug-in (M20.2)


# --- warm at start (Home speed, 8 Dec 2026) ----------------------------------------------------
# A web process compiled each template the first time a page used it: Home's twenty took about
# 0.2 s on a laptop and seconds on othor.ai's two-core server, so each process's first Home after
# a deploy took 5.6–5.8 s (7 Dec 2026). `warm` compiles them all once when the process starts, in
# a background thread (the process serves at once; a page that comes first compiles what it needs
# itself, as before). Jinja keeps them in the environment's cache; nothing is written anywhere.
WARM_FIRST = ("home/", "shells/", "components/", "base.html")


def warm() -> int:
    """Compile every page template (Home's first) into the environment's cache; how many."""
    import logging

    env = templates.env
    names = env.list_templates(filter_func=lambda n: n.endswith(".html"))
    names.sort(key=lambda n: not n.startswith(WARM_FIRST))
    done = 0
    for name in names:
        try:
            env.get_template(name)
            done += 1
        except Exception:  # one that doesn't compile fails on its own page, as before
            logging.getLogger(__name__).debug("template not warmed: %s", name, exc_info=True)
    return done


def warm_in_background() -> None:
    import threading

    threading.Thread(target=warm, name="othor-warm-templates", daemon=True).start()
