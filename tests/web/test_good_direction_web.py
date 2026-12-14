# SPDX-License-Identifier: Apache-2.0
"""Good direction on the Business Model page (0.40, the owner's version B, 26 Nov 2026): To review
is the first tab and the page opens on it while something waits; a Good direction row's Accept
and Accept all suggestions apply in place; the Numbers tab's Good when and Set by; the number
panel's Good when saves in place, a range with its two ends. On the steady-state night of Sun 1
Nov 2026. Needs `make dev && make seed`."""

from __future__ import annotations

import datetime as dt

import sqlalchemy as sa

from othor.core.models import Event
from othor.core.tenancy import tenant_scope
from othor.engine.models import Proposal
from othor.home import directions_ai
from othor.ontology import service
from tests.web.conftest import Env
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _post(env: Env, h: str, path: str, data: dict | None = None):
    tok = env.csrf(h + "/ontology")
    return env.client.post(h + path, data={"csrf": tok, **(data or {})}, follow_redirects=False)


def _body(svc, cid, key):
    with svc.sf() as s, tenant_scope(cid):
        return dict(next(r for r in service.active(s, ["metric"]) if r.key == key).body)


def _suggest(svc, cid, keys_unset=("export_share", "metres_dispatched", "returns_rate")):
    """The sample as an existing company before 0.40: these numbers have no setting; then the
    pass (code only: no model in the tests): returns rate is set from its name; Othor AI's
    drafts for the two unclear ones, as the after-seal pass would write them."""
    with svc.sf() as s, tenant_scope(cid):
        changes = [
            service.put(
                "metric",
                r.key,
                {k: v for k, v in r.body.items() if not k.startswith("good_")},
                exact=True,
            )
            for r in service.active(s, ["metric"])
            if r.key in keys_unset
        ]
        service.apply(s, changes, actor="o", reason="before 0.40")
        made = directions_ai.suggest(s, None, cid, spec={}, points=[], today=dt.date(2026, 11, 1))
        drafts = []
        for key, text, way, why in (
            (
                "export_share",
                "Export share: just watch it",
                "watch",
                "A bigger or smaller export share isn’t good or bad on its own.",
            ),
            (
                "metres_dispatched",
                "Metres dispatched: good when it goes up",
                "up",
                "More metres out usually means more sold.",
            ),
        ):
            p = Proposal(
                kind="direction",
                text=text,
                evidence={
                    "metric": key,
                    "way": way,
                    "low": None,
                    "high": None,
                    "by": "othor_ai",
                    "reason": why,
                    "confidence": "low",
                },
                origin={"rule": "good_direction"},
                fingerprint=f"direction:{key}",
                status="open",
            )
            s.add(p)
            drafts.append(p)
        s.commit()
        return made.applied, str(drafts[0].id)


def test_to_review_is_the_first_tab_and_opens_while_something_waits(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    _code, ai = _suggest(svc, cid)
    page = env.client.get(h + "/ontology").text
    tabs = page.split('aria-label="Business Model"', 1)[1].split("</nav>", 1)[0]
    assert tabs.index("To review · ") < tabs.index("Business &amp; Goals") < tabs.index("Numbers")
    assert 'id="tab-review" aria-controls="pane-review" aria-current="page"' in tabs
    pane = page.split('id="pane-review"', 1)[1].split('id="pane-business"', 1)[0]
    assert "Good direction" in pane and "Export share: just watch it" in pane
    assert "Othor AI · from its name" in pane and "Changes " in pane
    assert "isn’t good or bad on its own" in pane  # the reason, behind the (i)
    assert f'formaction="/ontology/directions/{ai}/accept"' in pane
    assert "Metres dispatched: good when it goes up" in pane
    assert "Returns rate" not in pane  # set from its name by the pass, nothing to review
    assert "data-accept-all" in pane  # 0.40.1: at the top
    assert "directions</button>" not in pane  # the bottom "Accept all N directions" is gone
    # 0.47.2 (ABG, 4 Dec: "To review 15 · 10 need you · Accept all 11"): each count says what
    # it counts; the button names its share of the tab's rows when some can't be accepted
    note = pane.split("data-directions-note>", 1)[1].split("</p>", 1)[0]
    assert "directions set from their names · " in note and note.endswith(" still to set"), note
    n = int(tabs.split("To review · ", 1)[1].split("<", 1)[0])
    label = pane.split("data-accept-all", 1)[1].split(">", 1)[1].split("</button>", 1)[0]
    acc = int(label.split(" ")[2 if label.startswith("Accept all") else 1])
    assert label == (f"Accept all {acc} suggestions" if acc == n else f"Accept {acc} of {n}")
    # ?tab= still opens any pane
    biz = env.client.get(h + "/ontology?tab=business").text
    assert 'id="tab-business" aria-controls="pane-business" aria-current="page"' in biz


def test_a_row_s_accept_takes_its_pick_in_place(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    _code, ai = _suggest(svc, cid)
    r = _post(env, h, f"/ontology/directions/{ai}/accept", {f"way_{ai}": "up"})
    assert r.status_code == 303
    assert r.headers["location"] == f"/ontology?decided={ai}&tab=review#proposals"
    b = _body(svc, cid, "export_share")
    assert (b["good_when"], b["good_by"]) == ("up", "you")  # changed on the row: theirs
    with svc.sf() as s, tenant_scope(cid):
        assert s.scalars(
            sa.select(Event).where(Event.action == "ontology.good_direction_changed")
        ).first()
    page = env.client.get(h + r.headers["location"]).text
    assert "Accepted · applies from tonight’s run" in page  # the row's Undo stays in place


def test_a_range_needs_both_ends(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    _code, ai = _suggest(svc, cid)
    r = env.client.post(
        h + f"/ontology/directions/{ai}/accept",
        data={"csrf": env.csrf(h + "/ontology"), f"way_{ai}": "range", f"low_{ai}": "30"},
        headers={"X-Othor-Inplace": "1", "HX-Request": "true"},
        follow_redirects=False,
    )
    assert r.status_code == 400 and "Enter both ends of the range" in r.text
    assert "good_when" not in _body(svc, cid, "export_share")
    r = _post(
        env,
        h,
        f"/ontology/directions/{ai}/accept",
        {f"way_{ai}": "range", f"low_{ai}": "20", f"high_{ai}": "30"},
    )
    b = _body(svc, cid, "export_share")
    assert (b["good_when"], b["good_low"], b["good_high"]) == ("range", "0.2", "0.3")  # a %


def test_accept_all_is_one_version(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    _suggest(svc, cid)
    with svc.sf() as s, tenant_scope(cid):
        before = service.current_number(s)
    r = _post(env, h, "/ontology/review/accept-all")
    assert (
        r.status_code == 303 and r.headers["location"] == f"/ontology?done={before + 1}&tab=review"
    )
    assert _body(svc, cid, "export_share")["good_when"] == "watch"
    assert _body(svc, cid, "returns_rate")["good_by"] == "name"
    with svc.sf() as s, tenant_scope(cid):
        assert service.current_number(s) == before + 1
        assert not s.scalars(
            sa.select(Proposal).where(Proposal.kind == "direction", Proposal.status == "open")
        ).first()


def test_the_numbers_tab_says_good_when_and_who_set_it(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    _suggest(svc, cid)
    page = env.client.get(h + "/ontology?tab=numbers&numbers=all").text
    pane = page.split('id="pane-numbers"', 1)[1].split('id="pane-patterns"', 1)[0]
    assert "<th>Good when</th><th>Set by</th>" in pane
    row = pane.split(">Net revenue<", 1)[1].split("</tr>", 1)[0]
    assert "Up" in row and "Your goal" in row  # the ₹60 Cr goal wins
    row = pane.split(">Cash balance<", 1)[1].split("</tr>", 1)[0]
    assert "Up" in row and "From its name" in row
    row = pane.split(">Export share<", 1)[1].split("</tr>", 1)[0]
    assert "Waiting for you" in row and "Othor AI suggests just watch it" in row


def test_the_panel_sets_it_in_place(night):  # noqa: F811
    env, h, cid, _rid, svc = night
    page = env.client.get(h + "/ontology?metric=dispatch_time").text
    assert ">Good when<" in page and 'action="/ontology/metric/dispatch_time/direction"' in page
    assert "Best between" in page  # days: a range can be set
    r = _post(
        env,
        h,
        "/ontology/metric/dispatch_time/direction",
        {"good_when": "range", "low": "3", "high": "5"},
    )
    assert r.status_code == 303 and r.headers["location"] == "/ontology?metric=dispatch_time"
    b = _body(svc, cid, "dispatch_time")
    assert (b["good_when"], b["good_low"], b["good_high"], b["good_by"]) == (
        "range",
        "3",
        "5",
        "you",
    )
    # a total over a period is never offered a range
    page = env.client.get(h + "/ontology?metric=collections").text
    form = page.split('action="/ontology/metric/collections/direction"', 1)[1].split("</form>", 1)[
        0
    ]
    assert 'value="range"' not in form


def test_the_last_decision_lands_on_business_and_goals(night, monkeypatch):  # noqa: F811
    """Confirming Othor AI's last decision lands on Business & Goals when nothing else waits,
    on To review (at the decisions) while something does."""
    from types import SimpleNamespace

    from othor.home import answers

    env, h, cid, _rid, svc = night
    one = SimpleNamespace(id="d1")
    left = {"n": [one]}
    monkeypatch.setattr(answers, "decided_records", lambda s: left["n"])
    from othor import figures

    monkeypatch.setattr(figures, "decided", lambda s: left["n"])  # the one count (0.48)

    def confirm(s, r, actor):
        left["n"] = []
        return None

    monkeypatch.setattr(answers, "confirm_decision", confirm)
    with svc.sf() as s, tenant_scope(cid):
        for p in s.scalars(sa.select(Proposal).where(Proposal.status == "open")):
            p.status = "declined"
        s.commit()
    r = _post(env, h, "/ontology/decided/d1/confirm")
    assert r.headers["location"] == "/ontology?tab=business"
    page = env.client.get(h + "/ontology").text
    assert 'id="tab-business" aria-controls="pane-business" aria-current="page"' in page
    left["n"] = [one, SimpleNamespace(id="d2")]
    monkeypatch.setattr(answers, "confirm_decision", lambda s, r, actor: left["n"].pop())
    r = _post(env, h, "/ontology/decided/d1/confirm")
    assert r.headers["location"] == "/ontology?tab=review#decided"


def _add(s, kind: str, text: str, evidence: dict, fp: str) -> str:
    p = Proposal(kind=kind, text=text, evidence=evidence, origin={}, fingerprint=fp, status="open")
    s.add(p)
    s.flush()
    return str(p.id)


def test_accept_all_suggestions_is_one_version_with_undo(night):  # noqa: F811
    """0.40.1 (owner, 26 Nov 2026): Accept all suggestions at the top of To review takes every
    row with a plain Accept (directions with their pick, areas, a known pattern...) in ONE
    version with one event each; Connect a source and Set it up rows are left; the toast's Undo
    takes the version back and the rows are open again."""
    from othor.ontology.models import OntologyVersion

    env, h, cid, _rid, svc = night
    _suggest(svc, cid)
    with svc.sf() as s, tenant_scope(cid):
        for p in s.scalars(sa.select(Proposal).where(Proposal.status == "open")):
            if p.kind != "direction":
                p.status = "declined"  # only this test's rows
        rec = next(r for r in service.active(s, ["metric"]) if r.key == "export_share")
        body = {k: v for k, v in rec.body.items() if k != "area"}  # no area yet: one to draft
        service.apply(s, [service.put("metric", rec.key, body, exact=True)], actor="o", reason="t")
        area = _add(
            s, "areas", "Areas for your numbers", {"areas": {"export_share": "Sales"}}, "areas:t"
        )
        pattern = _add(
            s,
            "suppression",
            "Diwali dip in Net revenue",
            {"window": ["2025-10-20", "2025-11-05"], "metric": "net_revenue", "name": "Diwali dip"},
            "suppression:t-diwali",
        )
        src = _add(
            s,
            "size_number",
            "Debtor days",
            {"status": "source", "needs": "your invoices", "rank": 1},
            "size:t-src",
        )
        table = _add(
            s, "size_number", "Repeat buyers", {"status": "table", "rank": 2}, "size:t-table"
        )
        s.commit()
        before = service.current_number(s)
    assert "area" not in _body(svc, cid, "export_share")

    page = env.client.get(h + "/ontology").text
    pane = page.split('id="pane-review"', 1)[1].split('id="pane-business"', 1)[0]
    # at the top, above the table: 2 directions + areas + the pattern
    assert pane.index("Accept 4 of 6<") < pane.index("<thead>")  # 0.47.2: 2 need a source or set-up
    assert pane.index("data-review-head") < pane.index("<thead>")
    assert "Connect a source" in pane

    r = _post(env, h, "/ontology/review/accept-all")
    n = before + 1
    assert r.status_code == 303 and r.headers["location"] == f"/ontology?done={n}&tab=review"
    b = _body(svc, cid, "export_share")
    assert (b["good_when"], b["area"]) == ("watch", "Sales")  # two rows, one record, merged
    assert _body(svc, cid, "metres_dispatched")["good_when"] == "up"
    with svc.sf() as s, tenant_scope(cid):
        assert service.current_number(s) == n
        v = s.scalars(sa.select(OntologyVersion).where(OntologyVersion.number == n)).one()
        assert v.reason == "Accepted all suggestions"
        assert any(x.key.startswith("proposed_") for x in service.active(s, ["known_pattern"]))
        rows = {str(p.id): p for p in s.scalars(sa.select(Proposal))}
        accepted = [p for p in rows.values() if p.status == "accepted"]
        ids = [p.id for p in accepted]
        assert len(accepted) == 4 and all(p.applied_version == n for p in accepted)
        assert rows[area].status == rows[pattern].status == "accepted"
        assert rows[src].status == rows[table].status == "open"  # another step: left as is
        evs = s.scalars(sa.select(Event).where(Event.action == "proposal.accepted")).all()
        assert {e.object_id for e in evs} >= {str(i) for i in ids}  # one event per item
        assert s.scalars(
            sa.select(Event).where(
                Event.action == "ontology.good_direction_changed",
                Event.object_id == "export_share",
            )
        ).first()
    page = env.client.get(h + r.headers["location"]).text
    assert f"Business Model v{n} · applies from tonight’s run" in page
    assert "Accepted all suggestions" in page and f"/ontology/versions/{n}/undo" in page

    # Undo: one click, the version back, the rows open again
    r = _post(env, h, f"/ontology/versions/{n}/undo", {"back": "/ontology?tab=review"})
    assert r.status_code == 303 and "nochange" not in r.headers["location"]
    b = _body(svc, cid, "export_share")
    assert "good_when" not in b and "area" not in b
    with svc.sf() as s, tenant_scope(cid):
        assert not any(x.key.startswith("proposed_") for x in service.active(s, ["known_pattern"]))
        back = s.scalars(sa.select(Proposal).where(Proposal.id.in_(ids))).all()
        assert len(back) == 4 and all(p.status == "open" for p in back)
        assert s.scalars(sa.select(Event).where(Event.action == "proposal.undone")).first()
    page = env.client.get(h + "/ontology?tab=review").text
    assert "Accept 4 of 6<" in page
