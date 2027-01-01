# SPDX-License-Identifier: Apache-2.0
"""Guard (Members 2.0, 0.49): a member sees their part of the business and nothing else.

Rohit Mehra, a member who covers Sales in the North region only, signs in to the sample company
on its 1 Nov night with every enterprise feature licensed. Every GET route the app has is
enumerated from the FastAPI router (as a new page is added it is checked here, the way the
cross-tenant guard checks every object), each requested as a page and as an htmx part, with its
path parameters filled with real objects in and out of his part (his brief, the company's
Leadership brief, a finding about South, the run). Every chat and MCP read tool is called as
him. The test fails when any of them shows another region, a customer or city outside North,
when a page that is not his renders its content instead of the calm one-line state, or when
anything answers 500. Also: his snooze and mute never change what the admins see, his Business
Model suggestions wait in the admins' To review, and Home's band is the member look for him and
the night look for the super admin. Needs `make dev && make seed`."""

from __future__ import annotations

import html
import re
import uuid
from typing import Any

import pytest
import sqlalchemy as sa

pytest.importorskip("othor_ee")

from fastapi.routing import APIRoute

from othor.core.tenancy import tenant_scope
from othor.engine.models import Finding, Mute, Snooze
from othor.web import member
from tests.web.test_chat_web import need_sources, sample  # noqa: F401

# by module, so the import block sorts the same with and without othor_ee (core-alone lint)
_world = pytest.importorskip("othor_ee.tests.members_world")
forbidden_names = _world.forbidden_names
member_brief = _world.member_brief
member_night = _world.member_night

HX = {"HX-Request": "true"}
# routes that answer before any sign-in check: the website's, sign-in, sign-up, health, the
# recipients' signed links (their own token decides) and the MCP's OAuth discovery
PUBLIC = re.compile(
    r"^/(healthz|apple-touch-icon|favicon|licences|robots|sitemap|login|signup|auth/|join|"
    r"l/|u/|\.well-known|_components|admin|ips|llms|llm-info|open-source|enterprise$|demo$|"
    r"pricing|othor-ai-promises|api-docs|announcements|about|whats-new|blog|history$|"
    r"changelog|security|product|engineering|performance|how-it-works|use-cases|compare|"
    r"6348fc76|learn|privacy|terms|refunds|subprocessors|contact|request-access|"
    r"sources/google/callback|static)"
)


def _routes(app: Any) -> list[APIRoute]:
    def walk(rs: Any) -> Any:
        for r in rs:
            if isinstance(r, APIRoute):
                yield r
            elif hasattr(r, "original_router"):
                yield from walk(r.original_router.routes)
            elif hasattr(r, "routes"):
                yield from walk(r.routes)

    return [r for r in walk(app.routes) if "GET" in r.methods]


def _fill(path: str, values: dict[str, str]) -> str:
    return re.sub(r"\{([a-z_]+)(:[a-z]+)?\}", lambda m: values.get(m.group(1), "x"), path)


def _visible(page: str) -> str:
    """Everything a person or a screen reader gets: text and attribute values (styles out)."""
    t = re.sub(r"<style.*?</style>", " ", page, flags=re.S)
    t = re.sub(r"<script[^>]*src=[^>]*></script>", " ", t)
    return html.unescape(t)


def _leaks(text: str, names: set[str]) -> list[str]:
    text = re.sub(r"Asia/Kolkata", " ", text)  # the company's time zone, not a place it sells
    return sorted(n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text))


def _dashboards(svc, cid, uid):
    """(an admin's private dashboard, one shared with the member) on the night, if Dashboards is
    there (Enterprise Edition); ("x", "x") in the core alone."""
    try:
        from othor_ee.discover import dash_load, matcher
        from othor_ee.discover import dashboards as dash
    except ImportError:
        return "x", "x"
    from othor.core.models import Membership

    line = "Cash: collections, days to pay by region, what's overdue, the 45-day goal, net revenue"
    with svc.sf() as s, tenant_scope(cid):
        owner = s.scalars(sa.select(Membership.user_id).where(Membership.role == "owner")).one()
        w = dash_load.world(s, svc.settings, None)
        if w is None:
            return "x", "x"
        out = []
        for name, people in (("Private", []), ("Shared", [str(uid)])):
            d = dash.draft(
                s,
                w.inp.spec,
                owner_id=owner,
                name=name,
                layout=matcher.draft(w, line).layout,
                line=line,
                actor="t",
                now=svc.clock(),
            )
            dash.apply(s, d, actor="t", now=svc.clock())
            if people:
                dash.share(s, d, people=people, email={"when": "off"}, actor="t", now=svc.clock())
            out.append(str(d.id))
        s.commit()
    return out[0], out[1]


def test_a_member_sees_only_their_part(tmp_path, tmp_path_factory, sample, need_sources):  # noqa: F811
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):
        names = forbidden_names(sample)
        mine = member_brief(svc, cid, uid)
        with svc.sf() as s, tenant_scope(cid):
            from othor.briefs.models import Brief
            from othor.engine.models import Run

            lead = s.scalars(sa.select(Brief).where(Brief.is_default.is_(True))).one()
            run_no = str(s.scalars(sa.select(Run.number).where(Run.id == rid)).one())
            out_fp = next(
                f.fingerprint
                for f in s.scalars(sa.select(Finding).where(Finding.run_id == rid))
                if f.breakdown == "region" and f.breakdown_value != "North"
            )
        # 0.50: an admin's private dashboard (never theirs to open) and one shared with them
        private, shared = _dashboards(svc, cid, uid)
        objects = [
            {"bid": str(mine), "fp": out_fp, "did": shared},
            {"bid": str(lead.id), "fp": out_fp, "did": private},
        ]
        base = {"number": run_no, "rid": str(rid), "fmt_": "md", "board": "4d", "step": "upload"}
        problems: list[str] = []
        seen = 0
        for r in _routes(env.app):
            if r.path == "/" or PUBLIC.match(r.path):
                continue
            many = any(k in r.path for k in ("{bid}", "{fp}", "{did"))
            for obj in objects if many else objects[:1]:
                url = _fill(r.path, {**base, **obj})
                allowed = member.may_open(url, "GET", {}, {"can_suggest": True})
                for headers in ({}, HX):
                    got = mc.get(h + url, headers=headers, follow_redirects=False)
                    seen += 1
                    where = f"{url}{' (htmx)' if headers else ''} → {got.status_code}"
                    if got.status_code >= 500:
                        problems.append(f"{where}: server error")
                        continue
                    if leaked := _leaks(_visible(got.text), names):
                        problems.append(f"{where}: shows {leaked[:6]}")
                    if not allowed and got.status_code == 200:
                        problems.append(f"{where}: a hidden page rendered")
        assert seen > 200, seen  # every route was asked (a broken enumeration finds none)
        assert not problems, "\n".join(problems)


def test_no_panel_opens_a_number_outside_their_part(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    """0.61.10 (a private report, 25 Dec 2026): a page's side panels are chosen by the query, not
    the path. Every page a member may open, with every panel the app knows and every number of the
    Business Model: no other region, no SQL, and never a number that isn't theirs."""
    from othor import figures
    from othor.briefs.scope import in_view

    panels = [*sorted(member.PANELS - {""}), "metric", "watch", "weather", "lights", "history"]
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        names = forbidden_names(sample)
        mine = member_brief(svc, cid, uid)
        with svc.sf() as s, tenant_scope(cid):
            metrics = figures.latest_spec(s)["metrics"]
        spec = {"metrics": metrics}
        out = {k for k in metrics if not in_view(_world.NORTH, "metric", k, spec)}
        assert {"cash_balance", "receivables_over_60"} <= out
        problems = []
        brief = f"/brief/{mine}"
        for page in ("/home", "/action-plan", "/sweep", "/forecasts", "/ontology", brief):
            for panel in panels:
                # every number where the panel was, one of another area's elsewhere
                keys = sorted(metrics) if page == brief and panel == "metric" else ["cash_balance"]
                for key in keys:
                    url = f"{page}?panel={panel}&metric={key}"
                    got = mc.get(h + url, follow_redirects=False)
                    text = _visible(got.text)
                    if got.status_code >= 500:
                        problems.append(f"{url}: {got.status_code}")
                    if leaked := _leaks(text, names):
                        problems.append(f"{url}: shows {leaked[:6]}")
                    if re.search(r"\bSELECT\b", text):
                        problems.append(f"{url}: shows SQL")
                    if key in out and got.status_code == 200:
                        name = str(metrics[key].get("name") or key)
                        if _leaks(text, {name}):
                            problems.append(f"{url}: shows {name}")
                    if panel == "metric" and got.status_code != 404:
                        problems.append(f"{url}: {got.status_code}, not the calm state")
        assert "panel=metric" not in mc.get(h + brief).text  # their tiles aren't links
        assert env.client.get(f"{h}{brief}?panel=metric&metric=net_revenue").status_code == 200
        assert not problems, "\n".join(problems)


def test_a_findings_query_and_run_are_an_admins(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    """0.61.12 (a private report, 25 Dec 2026): a finding in a member's part, on each address it
    opens at, with every tab the app knows: no SQL, no database's name, and no link to them. An
    admin still reads both."""
    from othor.briefs.scope import in_view
    from othor.web import sweep_view

    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):
        # a member of every Sales place: this night's findings are outside North
        wide = {**_world.NORTH, "only": {}, "others": {}, "company_totals": True}
        with svc.sf() as s, tenant_scope(cid):
            from othor import figures
            from othor.core.models import Membership

            m = s.scalars(sa.select(Membership).where(Membership.user_id == uid)).one()
            m.scope = wide
            s.commit()
            spec = figures.latest_spec(s)
            fps = [
                f.fingerprint
                for f in s.scalars(sa.select(Finding).where(Finding.run_id == rid))
                if in_view(wide, "finding", dict(f.body or {}), spec)
            ]
        mine = member_brief(svc, cid, uid, wide)
        tabs = [*sweep_view.PANEL_TABS, "other"]
        problems, opened = [], 0
        for fp in fps[:4]:
            for base in (f"/sweep/finding/{fp}", f"/brief/{mine}/finding/{fp}"):
                for tab in tabs:
                    url = f"{base}?tab={tab}"
                    got = mc.get(h + url, headers={**HX, "X-Othor-Panel": "overlay"})
                    if got.status_code != 200:
                        continue
                    opened += 1
                    text = _visible(got.text)
                    if re.search(r"\bSELECT\b|Run id|Input hash", text):
                        problems.append(f"{url}: shows the query or the run")
                    if "tab=sql" in text or "tab=run" in text:
                        problems.append(f"{url}: links to the query or the run")
        assert opened >= len(tabs), (opened, len(fps))
        page = mc.get(f"{h}/brief/{mine}?view=full")
        assert page.status_code == 200 and "tab=run" not in page.text
        assert not problems, "\n".join(problems)
        admin = env.client.get(f"{h}/sweep/finding/{fps[0]}?tab=sql")
        assert "SELECT" in admin.text and "tab=run" in admin.text


def test_a_narrowed_brief_keeps_its_wider_issues_from_a_member(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    """0.61.10 (a private report, 25 Dec 2026): the Leadership brief is narrowed to Sales in North
    after its issue was made. He may open the brief now, never the wider issue: not by page, date,
    issue, finding or PDF, nor on Home, the Action plan, the briefs' list or the Sweep report. The
    super admin still reads it."""
    from othor.briefs import service
    from othor.briefs.models import Brief, BriefIssue
    from othor.core import viewing

    NORTH = _world.NORTH
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        names = forbidden_names(sample)
        with svc.sf() as s, tenant_scope(cid):
            b = s.scalars(sa.select(Brief).where(Brief.is_default.is_(True))).one()
            iss = s.scalars(sa.select(BriefIssue).where(BriefIssue.brief_id == b.id)).one()
            scope = {k: NORTH[k] for k in ("areas", "metrics", "only", "exclude")}
            now = service.current(s, b)
            assert now is not None
            service.save_version(s, b, {**now.body, "scope": scope}, actor="t", reason="narrowed")
            s.commit()
            base, day, fp = f"/brief/{b.id}", iss.date, iss.body["items"][0]["fingerprint"]
            gone = [f"{base}?date={day}", f"{base}?issue={iss.id}", f"{base}/pdf?date={day}"]
            gone += [f"{base}/pdf", f"{base}/finding/{fp}?date={day}"]
        with svc.sf() as s, tenant_scope(cid), viewing.as_view(viewing.View(NORTH, uid, "R")):
            assert s.scalars(sa.select(BriefIssue)).all() == []
        problems = []
        for url in [base, *gone, "/home", "/action-plan", "/brief", "/sweep/report"]:
            for headers in ({}, HX):
                got = mc.get(h + url, headers=headers, follow_redirects=False)
                if leaked := _leaks(_visible(got.text), names):
                    problems.append(f"{url}: shows {leaked[:6]}")
                if got.status_code >= 500 or (url in gone and got.status_code != 404):
                    problems.append(f"{url}: {got.status_code}")
        assert mc.get(h + base).status_code == 200  # the brief itself is theirs to open now
        assert env.client.get(f"{h}{base}?date={day}").status_code == 200
        assert not problems, "\n".join(problems)


def test_member_tools_never_name_another_region(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    """Every chat and MCP read tool, called as the member, with its plain arguments and with
    arguments that name another region: nothing outside North comes back."""
    from othor import tools
    from othor.core import viewing
    from othor.core.models import Company

    NORTH = _world.NORTH

    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        names = forbidden_names(sample)
        tools._load()
        problems = []
        answered: set[str] = set()
        north: set[str] = set()
        view = viewing.View(NORTH, uid, "Rohit Mehra")
        with svc.sf() as s, tenant_scope(cid), viewing.as_view(view):
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            ctx = tools.Ctx(s, svc.settings, company, env.clock.t.date())
            for name, t in sorted(tools.REGISTRY.items()):
                if t.kind != "read":
                    continue
                props = t.args_schema.get("properties") or {}
                tries: list[dict[str, Any]] = [{}]
                for k, p in props.items():
                    if p.get("enum"):
                        tries += [{k: v} for v in p["enum"]]
                    elif p.get("type") == "string":
                        tries += [{k: "South"}, {k: "net_revenue"}, {k: "region"}]
                if "metric" in props:  # a number with each way it splits, and another region
                    for m in ("net_revenue", "invoiced_value", "export_share", "order_book"):
                        tries.append({"metric": m})
                        if "by" in props:
                            tries += [
                                {"metric": m, "by": b}
                                for b in ("region", "customer", "city", "plant", "South")
                            ]
                for args in tries:
                    try:
                        card = tools.call(ctx, name, args, actor=str(uid), role="member")
                    except tools.Refused:
                        continue
                    except Exception as e:  # a tool that can't take the argument
                        if "required" in str(e) or isinstance(e, (KeyError, ValueError)):
                            continue
                        raise
                    if leaked := _leaks(str(card.as_json()), names):
                        problems.append(f"{name}({args}): {leaked[:6]}")
                    if re.search(r"\bSELECT\b", str(card.as_json())):  # 0.61.12: an admin's
                        problems.append(f"{name}({args}): shows SQL")
                    answered.add(name)
                    north |= {name} if "North" in str(card.as_json()) else set()
            # 0.61.17: the names his chat is given: his numbers and goals, no table names
            from othor import figures
            from othor.chat.turn import pack

            pk, spec = pack(ctx), figures.latest_spec(s)
            theirs = {n["key"] for n in pk["numbers"]}
            assert "net_revenue" in theirs and "receivables_over_60" not in theirs
            assert theirs < {k for k in spec["metrics"]} and pk["tables"] == []
            assert all(g["number"] in theirs for g in pk["goals"])
            assert not _leaks(str(pk), names)
            # another area's number: by its key, refused before anything runs; by its name, not
            # one of theirs, so no figure comes back
            with pytest.raises(tools.Refused):
                tools.call(
                    ctx, "metric", {"metric": "receivables_over_60"}, actor=str(uid), role="member"
                )
            for want in ("Receivables over 60 days", "freight", "Cash balance"):
                try:
                    card = tools.call(
                        ctx, "metric", {"metric": want}, actor=str(uid), role="member"
                    )
                except tools.Refused:
                    continue
                assert not card.facts and not card.table, (want, card.as_json())
            with pytest.raises(tools.Refused):  # an admin's tool
                tools.call(ctx, "audit_search", {}, actor=str(uid), role="member")
        assert not problems, "\n".join(problems)
        assert answered <= tools.MEMBER_TOOLS, answered - tools.MEMBER_TOOLS
        assert north, "no tool showed North at all"


def test_a_members_goal_draft_never_shows_another_parts_goal(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    """A member drafts a goal on their own number and names another area's goal as the one it
    replaces: the answer is as if there were no such goal, never its number, target or date."""
    from othor import tools
    from othor.core import viewing
    from othor.core.models import Company
    from othor.ontology import service

    # Sales, every region; DSO is worked out from it, but numbers shared with others are off
    part = {**_world.NORTH, "only": {}, "others": {}, "shared_numbers": False}
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        tools._load()
        with svc.sf() as s, tenant_scope(cid):
            theirs = next(r for r in service.active(s, ["goal"]) if r.body["metric"] == "dso")
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            ctx = tools.Ctx(s, svc.settings, company, env.clock.t.date())
            args = {
                "metric": "net_revenue",
                "target": "70 crore",
                "by": "2027-03-30",
                "said": "make it 70 crore by 30 March 2027",
            }
            named = {**args, "replaces": theirs.key}
            name = "DSO"  # its number, in "I'd change DSO … to …"
            assert name in str(tools.call(ctx, "draft_goal", named, actor="t").as_json())
            with viewing.as_view(viewing.View(part, uid, "Rohit Mehra")):
                card = tools.call(ctx, "draft_goal", args, actor=str(uid), role="member")
                assert name not in str(card.as_json())
                with pytest.raises(tools.Refused) as e:
                    tools.call(ctx, "draft_goal", named, actor=str(uid), role="member")
                assert "there's no goal" in str(e.value)


def test_member_holds_are_their_own(tmp_path, tmp_path_factory, sample, need_sources):  # noqa: F811
    """A member's snooze and mute hide a finding for them only: the rows carry their id, the
    night's inputs and the admins' pages never read them."""
    from othor.engine import holds, orchestrator

    def count(page: str) -> str:
        return re.search(r"Suppressed · (\d+)", page).group(1)  # type: ignore[union-attr]

    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        before = count(env.client.get(h + "/sweep?tab=suppressed").text)
        with svc.sf() as s, tenant_scope(cid):
            f = s.scalars(sa.select(Finding).where(Finding.run_id == rid)).first()
            body = {**dict(f.body), "fingerprint": f.fingerprint}
            holds.snooze(s, body, actor=str(uid), today=env.clock.t.date(), user_id=uid)
            holds.mute(s, body, actor=str(uid), user_id=uid)
            s.commit()
            night = orchestrator.active_holds(s, env.clock.t.date())
            assert night == {"snoozes": [], "mutes": []} or all(
                x.get("fingerprint") != f.fingerprint for x in night["snoozes"]
            )
            assert not night["mutes"] or all(
                m["pattern"] != s.scalars(sa.select(Mute.pattern)).first() for m in night["mutes"]
            )
            assert holds.active(s, env.clock.t.date()) == ([], [])  # an admin's view
            assert s.scalars(sa.select(Snooze.user_id)).all() == [uid]
        assert count(env.client.get(h + "/sweep?tab=suppressed").text) == before


def test_home_band_is_the_member_look_for_members_only(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        mine = mc.get(h + "/home").text
        assert 'class="weather is-member"' in mine
        assert "Rohit Mehra · Sales, North" in mine
        admin = env.client.get(h + "/home").text
        assert "is-member" not in admin and "Rohit Mehra · Sales, North" not in admin


def test_a_member_menu(tmp_path, tmp_path_factory, sample, need_sources):  # noqa: F811
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        nav = mc.get(h + "/home").text.split('class="nav-links"', 1)[1].split("</div>", 1)[0]
        hrefs = re.findall(r'class="nav-item[^"]*" href="([^"]+)"', nav)
        # 0.50: their Dashboards (Enterprise Edition) after Forecasts, as in the admins' menu
        core = ["/home", "/action-plan", "/brief", "/sweep", "/forecasts", "/ontology"]
        assert [x for x in hrefs if x != "/dashboards"] == core
        assert "/dashboards" in hrefs
        assert uuid.UUID(str(uid))


def _member_csrf(mc: Any, h: str) -> str:
    mc.get(h + "/ask")
    return str(
        max(
            (c for c in mc.cookies.jar if c.name == "othor_csrf"), key=lambda c: len(c.domain)
        ).value
    )


def test_member_suggestions_wait_in_to_review(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    """A member's Apply on a Business Model draft in their own chat sends it: one open
    `member_change` proposal "from Rohit Mehra · Tell Othor AI" in the admins' To review, an
    event, and no new Business Model version until an admin accepts it."""
    from othor.chat import history
    from othor.core.events import Event
    from othor.engine import proposals
    from othor.engine.models import Proposal
    from othor.ontology import service
    from othor.setup.models import ChatMessage

    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        with svc.sf() as s, tenant_scope(cid):
            version = service.current_number(s)
            t = history.for_question(s, uid, None, "North dealers count as Sales")
            draft = {
                "kind": "business_fact",
                "title": "A note about North’s dealers",
                "rows": [["Note", "", "North dealers order through Delhi"]],
                "changes": [
                    {
                        "type": "business_fact",
                        "key": "north_dealers",
                        "body": {"text": "North dealers order through Delhi", "kind": "other"},
                    }
                ],
                "ok": True,
                "state": "waiting",
                "version": version,
            }
            m = ChatMessage(
                thread_id=t.id,
                role="ai",
                text="",
                proposal={"kind": "turn", "cards": [], "draft": draft},
            )
            s.add(m)
            s.commit()
            mid, tid = str(m.id), str(t.id)
        page = mc.get(h + f"/ask?c={tid}&go=1").text
        assert "Send to an admin" in page
        got = mc.post(
            h + "/othor/turn/apply",
            data={"csrf": _member_csrf(mc, h), "message": mid, "back": f"/ask?c={tid}", "c": tid},
            follow_redirects=False,
        )
        assert got.status_code == 303, got.text[:300]
        with svc.sf() as s, tenant_scope(cid):
            assert service.current_number(s) == version  # nothing changed
            p = s.scalars(sa.select(Proposal).where(Proposal.kind == "member_change")).one()
            assert p.status == "open" and p.origin["from_name"] == "Rohit Mehra"
            assert s.scalars(sa.select(Event).where(Event.action == "member.proposal_sent")).one()
            stored = s.get(ChatMessage, uuid.UUID(mid))
            assert stored.proposal["draft"]["state"] == "sent" and not stored.applied
        assert "Sent to the admins’ To review" in mc.get(h + f"/ask?c={tid}&go=1").text
        review = env.client.get(h + "/ontology?tab=review").text
        assert "from Rohit Mehra · Tell Othor AI" in review
        # board e: it leads To review, applied on its own row (Apply, Not now), never in Accept all
        rows = review.split("<tbody data-rows>", 1)[1]
        first = rows.split("</tr>", 1)[0]
        assert "from Rohit Mehra" in first and ">Apply<" in first and ">Not now<" in first
        assert not proposals.can_accept(p)
        assert re.search(r"Accept all \d+ suggestions", review), "a member's row counted in all"
        # a second press sends nothing more
        mc.post(
            h + "/othor/turn/apply",
            data={"csrf": _member_csrf(mc, h), "message": mid, "back": "/ask", "c": tid},
        )
        with svc.sf() as s, tenant_scope(cid):
            assert (
                len(s.scalars(sa.select(Proposal).where(Proposal.kind == "member_change")).all())
                == 1
            )


def test_a_member_sees_their_north(tmp_path, tmp_path_factory, sample, need_sources):  # noqa: F811
    """The other side of the guard: what is theirs shows (North on Sweep, their brief, their
    numbers on the Business Model), so an empty page can't pass for a safe one."""
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        mine = member_brief(svc, cid, uid)
        assert mc.get(h + "/sweep").status_code == 200  # (the 1 Nov night has no North finding)
        briefs = mc.get(h + "/brief").text
        assert "Sales · North" in briefs
        # no step that would answer the calm state: New brief, suggested briefs, the top bar's menu
        assert 'href="/brief/new"' not in briefs and "Suggested briefs" not in briefs
        for page in (briefs, mc.get(h + "/sweep").text):
            assert '<div id="app-actions"></div>' in page
        assert mc.get(h + f"/brief/{mine}").status_code == 200
        bm = mc.get(h + "/ontology").text
        assert "The numbers in what you cover: Sales, North." in html.unescape(bm)
        assert "Region · North only" in bm
        # 0.49.1: a number none of their places limits says so, in the same chip
        assert '<span class="chip">Whole company</span>' in bm


def test_no_word_in_a_question_reaches_another_areas_number(
    tmp_path,
    tmp_path_factory,
    sample,  # noqa: F811
    need_sources,  # noqa: F811
):
    """0.61.19 (a private report, 28 Dec 2026): the gate read a word as the member's one number and
    the tool read the word again, over the whole company. Every word of every number's name, with
    every tool that takes a number: no other area's number is named, and several numbers that fit
    a word are named without a figure."""
    from othor import figures, tools
    from othor.briefs.scope import in_view
    from othor.core import viewing
    from othor.core.models import Company

    north = _world.NORTH
    with member_night(tmp_path, tmp_path_factory, sample) as (env, h, cid, rid, svc, mc, uid):  # noqa: RUF059
        tools._load()
        view = viewing.View(north, uid, "Rohit Mehra")
        problems, answered = [], 0
        with svc.sf() as s, tenant_scope(cid), viewing.as_view(view):
            company = s.scalars(sa.select(Company).where(Company.id == cid)).one()
            ctx = tools.Ctx(s, svc.settings, company, env.clock.t.date())
            spec = figures.latest_spec(s)
            names = {k: str(m.get("name") or k) for k, m in spec["metrics"].items()}
            out = {n for k, n in names.items() if not in_view(north, "metric", k, spec)}
            theirs = set(names.values()) - out
            assert out and theirs
            words = {w for n in names.values() for w in re.findall(r"[A-Za-z]{2,}", n.lower())}
            words |= {w for k in names for w in k.split("_") if len(w) > 1}
            for word in sorted(words):
                for name, extra in (
                    ("metric", {}),
                    ("definition", {}),
                    ("compare", {}),
                    ("why_changed", {}),
                    ("breakdown", {"by": "region"}),
                ):
                    args = {"metric": word, **extra}
                    try:
                        card = tools.call(ctx, name, args, actor=str(uid), role="member")
                    except tools.Refused:
                        continue
                    answered += 1
                    if card.data.get("ambiguous"):
                        assert not card.facts, (name, word)
                    # the facts, lines and title: a definition may name what a number is made of
                    said = str([card.title, card.facts]) if name == "metric" else card.title
                    for n in sorted(theirs, key=len, reverse=True):
                        said = said.lower().replace(n.lower(), " ")  # "Average order value"
                    if hit := [n for n in out if n.lower() in said.lower()]:
                        problems.append(f"{name}({word}): {hit[:4]} in {said[:120]}")
        assert answered > 20, answered
        assert not problems, "\n".join(problems)
