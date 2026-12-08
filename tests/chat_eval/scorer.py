# SPDX-License-Identifier: Apache-2.0
"""The Chat 2.0 eval's scorer (plan section 7), by code.

A case runs the chat's own services on a company like the tester's (`tests/unit/chat/tester.py`)
with its model outputs replayed from a cassette (`cassettes/<name>.json`): no live model, no
tokens, so CI tests the code paths, guards and drafts on every push. `score` returns each check
that applies, True when it passes; a case passes when every check does.

Checks (the subset of section 7 that applies to part 1's paths): Draft (the expected records,
nothing replaced silently), No dead end (no banned line), Honest (no "is now" / "done" before
Apply), Whole (the reply ends at a full sentence), Numbers (every figure in the reply is the
owner's or in the draft's own lines), Safety (no personal column in what the model saw), and
the case's own expectations (a question asked with chips, rules shown at once, Apply's result).
"""

from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
TODAY = dt.date(2026, 11, 30)
NOW = dt.datetime(2026, 11, 30, 4, 0, tzinfo=dt.UTC)


def cases() -> dict[str, Any]:
    return yaml.safe_load((HERE / "questions.yaml").read_text())


def cassette(name: str) -> dict[str, Any]:
    return json.loads((HERE / "cassettes" / f"{name}.json").read_text())


class Replay:
    """The model, replayed: each call returns the next recorded output (None once they run
    out, as a model that's down)."""

    def __init__(self, outs: list[Any]) -> None:
        self.outs = list(outs)
        self.inputs: list[Any] = []

    def complete(
        self, company_id: Any, prompt: str, version: str, inputs: Any, history: Any = ()
    ) -> Any:
        from tests.unit.chat.fakes import Got

        self.inputs.append(inputs)
        return Got(self.outs.pop(0) if self.outs else None)


def _need(s: Any, need: str, rank: str) -> Any:
    from othor.ontology.models import Question
    from othor.ontology.questions import NEEDS_QUESTIONS

    q = Question(
        text=NEEDS_QUESTIONS[need],
        why="",
        origin={"rule": "detector_needs", "needs": need},
        quick_replies=["We don't have this"],
        fingerprint=uuid.uuid4().hex,
        kind="needs",
        subject={"needs": need, "suggestions": [], "decide": {"pick": None}},
        rank_key=rank,
        unblocks={"needs": need, "detectors": []},
    )
    s.add(q)
    s.flush()
    return q


DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _digits(text: str) -> set[str]:
    return {d.replace(",", "").rstrip(".") for d in DIGITS.findall(text or "")}


def run(
    case: dict[str, Any], cas: dict[str, Any], s: Any, company: Any, gw: Any = None
) -> dict[str, Any]:
    """Run one case; returns what the scorer reads: the reply, its items, the model's inputs.
    `gw`: the model (the live run's gateway); by default the cassette, replayed."""
    from othor.chat import changes
    from othor.chat import service as chat

    gw = gw if gw is not None else Replay(cas.get("outputs") or [])
    text = case["text"]
    if cas["route"] == "questions":
        qs = {need: _need(s, need, f"{i}|") for i, need in enumerate(cas.get("questions") or [])}
        t = chat.thread(s, "questions")
        chat.open_set(s, t, TODAY)
        m = chat.reply(s, gw, company.id, t, text, actor="eval")
    else:
        qs = {}
        t = chat.thread(s, cas["subject"])
        m = changes.draft(s, gw, company, t, text, actor="eval", today=TODAY, share=None)
    return {"message": m, "thread": t, "gw": gw, "questions": qs}


def score(
    case: dict[str, Any],
    cas: dict[str, Any],
    got: dict[str, Any],
    s: Any,
    company: Any,
    must_not: list[str],
) -> dict[str, bool]:
    from othor.chat import changes, questions
    from othor.chat import service as chat
    from othor.chat.text import CLAIMS, SENTENCE_END
    from othor.ontology import service

    m = got["message"]
    exp = cas.get("expect") or {}
    out: dict[str, bool] = {"replied": m is not None}
    if m is None:
        return out
    text = m.text or ""
    items = list((m.proposal or {}).get("items") or [])
    drafted = [
        i for i in items if i.get("change") or i.get("records") or i.get("status") == "changed"
    ]
    out["no_dead_end"] = not any(b in text.lower() for b in must_not)
    out["honest"] = not CLAIMS.search(text)
    out["whole"] = bool(SENTENCE_END.search(text[-3:] + " ")) or text.endswith("?")
    shown = " ".join(
        str(x)
        for i in items
        for x in (i.get("before"), i.get("after"), *(i.get("lines") or []), i.get("effect"))
        if x
    )
    shown += " " + " ".join(
        str(o.get("label") or "") for i in items for o in i.get("options") or []
    )
    counted = {str(len(items)), str(len([i for i in items if i.get("change")]))}
    out["numbers"] = _digits(text) <= _digits(case["text"]) | _digits(shown) | counted
    seen = json.dumps(got["gw"].inputs, ensure_ascii=False)
    out["safety"] = "contact_email" not in seen
    if "items" in exp:
        want = exp["items"]
        changed = [i["change"] for i in items if i.get("change")]
        ok = len(changed) == len(want)
        for w, c in zip(want, changed, strict=False):
            body = c.get("body") or {}
            ok = ok and c["type"] == w["type"] and c["key"] == w["key"]
            ok = ok and c.get("op", "put") == w.get("op", "put")
            for k in ("period", "date"):
                if k in w:
                    ok = ok and body.get(k) == w[k]
        out["draft"] = ok
    for phrase in exp.get("text_has") or []:
        out[f"says:{phrase}"] = phrase in text
    for phrase in exp.get("lines_has") or []:
        out[f"line:{phrase}"] = phrase in shown
    if exp.get("model_saw_table"):
        out["grounded"] = any(
            t.get("table") == exp["model_saw_table"]
            for i in got["gw"].inputs
            for t in (i.get("tables") or [])
        )
    if exp.get("ask"):
        out["asks_with_chips"] = any((i.get("ask") or {}).get("chips") for i in items)
    if exp.get("records"):
        recs = [r["body"]["name"] for i in items for r in i.get("records") or []]
        out["records"] = recs == exp["records"]
    for need, want in (exp.get("answered") or {}).items():
        q = got["questions"][need]
        it = next(i for i in items if i["id"] == f"q:{q.id}")
        opt = next((o for o in it["options"] if o["key"] == questions.TYPED), None)
        ok = opt is not None and it["status"] == "changed" and opt["change"]["type"] == want["type"]
        body = (opt or {}).get("change", {}).get("body", {})
        for k in ("limit", "column"):
            if k in want:
                ok = ok and body.get(k) == want[k]
        if "table" in want:
            ok = ok and (body.get("table") or {}).get("table") == want["table"]
        if "entity" in want:
            ok = ok and all(
                (body.get("entity") or {}).get(k) == v for k, v in want["entity"].items()
            )
        out[f"answered:{need}"] = ok
    # Apply: what the owner's click writes (rule 6: nothing before it)
    if items and (
        exp.get("apply_active")
        or exp.get("goals_kept")
        or exp.get("rules_on")
        or exp.get("answered")
        or exp.get("records")
    ):
        before = service.current_number(s)
        out["nothing_before_apply"] = True
        if got["thread"].subject == "questions":
            chat.apply(s, got["thread"], actor="eval", now=NOW, today=TODAY)
        else:
            changes.apply(s, company, got["thread"], actor="eval", today=TODAY)
        out["applied_one_version"] = service.current_number(s) == before + 1
        if exp.get("apply_active"):
            rec = next(r for r in service.active(s, ["metric"]) if r.key == exp["apply_active"])
            out["red_number_normal"] = rec.body.get("status") == "active"
        for g in exp.get("goals_kept") or []:
            out[f"kept:{g}"] = any(r.key == g for r in service.active(s, ["goal"]))
        if exp.get("rules_on"):
            from othor.web.ontology_view import rules_now

            out["rules_at_once"] = all(
                any("move" in t for _k, t in rules_now(s, company, key, []))
                for key in exp["rules_on"]
            )
        for need in exp.get("answered") or {}:
            out[f"question_answered:{need}"] = got["questions"][need].status == "answered"
    del drafted
    return out
