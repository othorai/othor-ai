# SPDX-License-Identifier: Apache-2.0
"""0.43 (Chat 2.0, part 1): the tester's chat fixes, on the sample's 1 Nov night."""

from __future__ import annotations

import html
import json

from othor.ai.gateway import ProviderReply
from othor.core.tenancy import tenant_scope
from othor.ontology import service
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_in_place import _post
from tests.web.test_sweep_web import night  # noqa: F401

PAIR = {
    "op": "put",
    "type": "rule",
    "key": "pair_net_revenue_invoiced_value",
    "body_json": json.dumps(
        {
            "kind": "pair",
            "text": "Net revenue moves with invoiced value",
            "over": ["net_revenue", "invoiced_value"],
            "relation": "together",
        }
    ),
}


def fake(monkeypatch, outs):  # type: ignore[no-untyped-def]
    from othor.web.routes import othor_chat as routes

    it = iter(outs)

    class Fake:
        name, configured = "fake", True

        def call(self, system, messages, schema, max_tokens=0):  # type: ignore[no-untyped-def]
            return ProviderReply(json.dumps(next(it)), "fake", 1, 1)

    monkeypatch.setattr(routes, "provider_for", lambda settings: Fake())


def page(env, h, path):  # type: ignore[no-untyped-def]
    return html.unescape(env.client.get(h + path).text)


def test_a_rule_applied_in_chat_shows_at_once_on_both_numbers(night, monkeypatch):  # noqa: F811
    """#205 (tester #3, eval 22/71): after Apply, "Rules it follows" on both numbers' panels
    lists the pair before any night has run."""
    env, h, cid, _rid, svc = night
    subject = "ontology"
    back = f"/ontology?panel=othor&subject={subject}"
    fake(
        monkeypatch,
        [{"changes": [PAIR], "reply": "Done, they now move together.", "clarify": None}],
    )
    _post(
        env,
        h,
        "/othor/reply",
        {"subject": subject, "text": "Net revenue moves with invoiced value", "back": back},
    )
    chat = page(env, h, back).split('id="othor-chat"', 1)[1]
    assert "now move together" not in chat  # no "done" before Apply
    _post(env, h, "/othor/apply", {"subject": subject, "back": back})
    with svc.sf() as s, tenant_scope(cid):
        assert any(r.key == PAIR["key"] for r in service.active(s, ["rule"]))
    for key in ("net_revenue", "invoiced_value"):
        p = page(env, h, f"/ontology?metric={key}")
        rules = p.split("Rules it follows", 1)[1].split("Used in", 1)[0]
        assert "Net revenue moves with invoiced value" in rules, key


def test_a_number_waiting_on_a_source_says_it_once(night):  # noqa: F811
    """#227: the need is said once (no repeat in the definition), no roadmap line."""
    env, h, *_ = night
    p = page(env, h, "/ontology?metric=order_book_value").split('id="overlay"', 1)[1]
    assert p.count("Order tracker FY27 · Open orders (Google Sheets)") == 1
    assert "which isn’t connected" in p and "later release" not in p and "A CRM" not in p
    assert "Connect a source" in p and "Needs a source" in p


def test_a_skip_suggestion_says_skip(night):  # noqa: F811
    """#204: when Othor AI's suggestion is to skip, the button says Skip, never Apply."""
    import uuid

    from othor.ontology.models import Question

    env, h, cid, _rid, svc = night
    with svc.sf() as s, tenant_scope(cid):
        q = Question(
            text="Which plant does KC belong to?",
            why="",
            origin={},
            quick_replies=[],
            fingerprint=uuid.uuid4().hex,
            kind="unmapped_plant",
            subject={"prefix": "KC"},
            rank_key="0|",
        )
        s.add(q)
        s.commit()
        qid = q.id
    p = page(env, h, f"/home?panel=othor&subject=questions&item=q:{qid}")
    chat = p.split('id="othor-chat"', 1)[1]
    assert "Skip for now" in chat
    assert ">Skip</button>" in chat.replace("\n", "") or ">Skip<" in chat
    assert ">Apply</button>" not in chat
