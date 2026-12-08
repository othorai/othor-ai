# SPDX-License-Identifier: Apache-2.0
"""#178 (owner, 27 Nov 2026): when a goal's target changes in the chat (the goal editor or Tell
Othor AI), a name that carries the old target follows it ("DSO under 45 days by 31 Mar" → "DSO
under 42 days by 31 Mar"), as a ticked second line on the change; unticked, the old name stays."""

from __future__ import annotations

from othor.chat import changes, goals, pending
from othor.core.tenancy import tenant_scope

DSO = {
    "name": "DSO under 45 days by 31 Mar",
    "metric": "dso",
    "target": "42",
    "direction": "at_most",
    "by": "2027-03-31",
}


def _change(**body):
    return {"op": "put", "type": "goal", "key": "dso_under_45", "body": {**DSO, **body}}


def test_tell_othor_ai_target_change_renames(world) -> None:
    with world.sf() as s, tenant_scope(world.cid):
        ch, r = changes._goal_name(s, _change())
        assert r == {"from": "DSO under 45 days by 31 Mar", "to": "DSO under 42 days by 31 Mar"}
        assert ch["body"]["name"] == "DSO under 42 days by 31 Mar"
        # a name Othor AI drafted differently stays as drafted
        ch, r = changes._goal_name(s, _change(name="Collections fast"))
        assert r is None and ch["body"]["name"] == "Collections fast"
        # the same target: nothing to follow
        assert changes._goal_name(s, _change(target="45"))[1] is None


def test_goal_editor_options_carry_the_new_name(world) -> None:
    spec = {"metrics": {"dso": {"name": "DSO", "unit": "days"}}}
    opt = {"key": "o1", "label": "DSO at most 42 d", "change": _change(name="DSO")}
    other = {"key": "o2", "label": "x", "change": _change(name="Revenue", metric="net_revenue")}
    with world.sf() as s, tenant_scope(world.cid):
        got = goals.follow_name(s, spec, "dso_under_45", [opt, other])
    assert got[0]["change"]["body"]["name"] == "DSO under 42 days by 31 Mar"
    assert got[0]["rename"]["from"] == "DSO under 45 days by 31 Mar"
    assert "rename" not in got[1]


def test_untick_keeps_the_old_name() -> None:
    ch = _change(name="DSO under 42 days by 31 Mar")
    item = {
        "id": "c:1",
        "status": "pick",
        "choice": "apply",
        "options": [{"key": "apply", "label": ""}],
        "change": ch,
        "rename": {"from": "DSO under 45 days by 31 Mar", "to": "DSO under 42 days by 31 Mar"},
    }
    assert changes._picked(item)["change"]["body"]["name"] == "DSO under 42 days by 31 Mar"
    (off,), dropped = pending.edit([item], [{"id": "c:1", "action": "keep_name"}])
    assert not dropped and off["keep_name"] is True
    assert changes._picked(off)["change"]["body"]["name"] == "DSO under 45 days by 31 Mar"
    (on,), _ = pending.edit([off], [{"id": "c:1", "action": "use_name"}])
    assert changes._picked(on)["change"]["body"]["name"] == "DSO under 42 days by 31 Mar"


def test_the_line_is_shown_and_the_tick_is_one_click() -> None:
    from othor.web.othor_chat_view import _items

    item = {
        "id": "c:1",
        "kind": "change",
        "text": "Change · Goals",
        "status": "pick",
        "choice": "apply",
        "options": [{"key": "apply", "label": "DSO at most 42 d"}],
        "change": _change(name="DSO under 42 days by 31 Mar"),
        "rename": {"from": "DSO under 45 days by 31 Mar", "to": "DSO under 42 days by 31 Mar"},
    }
    (row,) = _items([item], {})
    assert row["rename"] == "Name: DSO under 45 days by 31 Mar → DSO under 42 days by 31 Mar"
    assert row["keep_name"] is False
