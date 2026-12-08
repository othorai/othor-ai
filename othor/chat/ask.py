# SPDX-License-Identifier: Apache-2.0
"""Ask v0.1 in the one Othor AI chat (0.26, M26.6): "Ask Othor AI" in every top bar.

A question → `ask_route` v1 picks one read-only tool and its arguments from the registry's names,
descriptions and schemas (never a row) → the tool runs through the one gate (`othor.tools.call`:
role, schema, audit) → `ask_answer` v2 (0.28.4: short formatted paragraphs) words the answer
from the card's computed facts; a sentence with a figure the card doesn't hold is not shown (the
card shows alone), and one whose direction or count contradicts the card is dropped (#120,
`guards.contradiction`). The card is stored with the message, with where it came from; the answer's
numbers are always the card's (rule 1).

A change request ("move the Diwali goal") is drafted at once in the Business Model chat, to
review and apply there. Without a model: the question's words are matched to a tool, and the
card shows without words (rule 4)."""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from othor import tools
from othor.ai.slots import Slots, keep_clean
from othor.chat.text import whole
from othor.core.events import record_event
from othor.core.tenancy import Repo
from othor.setup.models import ChatMessage, ChatThread

log = logging.getLogger(__name__)

# v3 (0.37, #122): the card's figures go as labelled slots, the model writes slots and code fills
# them; v2 stays for the provenance of answers worded before
ROUTE, ANSWER = ("ask_route", "v1"), ("ask_answer", "v3")
NONE = (
    "I can answer about your numbers, what Sweep found, which checks ran, your Business Model's "
    "changes and the questions waiting for you. Try one of those."
)
CHANGE = "I couldn't draft that as a change. Open the Business Model chat and say it another way."


def _route(
    gateway: Any, company_id: Any, text: str, hist: tuple[dict[str, Any], ...]
) -> tuple[str | None, dict[str, Any], bool, str, str]:
    """(tool, args, change?, reply, guard)."""
    if gateway is None:
        return tools.match(text), {}, False, "", "template:no-model"
    got = gateway.complete(
        company_id, *ROUTE, {"question": text, "tools": tools.listing()}, history=hist
    )
    out = got.output if got.ok and isinstance(got.output, dict) else None
    if out is None:  # the model is down: code's match
        return tools.match(text), {}, False, "", got.guard
    try:
        args = json.loads(str(out.get("args_json") or "{}"))
    except ValueError:
        args = {}
    raw = out.get("tool")
    tool = raw.strip() if isinstance(raw, str) else None
    if not tool or tool.lower() in ("null", "none"):  # #119: a model's "null" is no tool
        tool = None
    return (
        tool,
        args if isinstance(args, dict) else {},
        bool(out.get("change")),
        whole(str(out.get("reply") or ""), 300),
        got.guard,
    )


def slotted(text: str, card: tools.Card) -> tuple[dict[str, Any], Slots]:
    """The answer's input (#122): each fact's value is its own slot, labelled ({n1} =
    "Suppressed: 2"), so one figure under two labels is two slots; numbers in the title and
    lines are slots too. The model never sees a bare figure it could put under the wrong label."""
    slots = Slots()
    facts = [
        {"slot": slots.new(str(v), f"{label}: {v}"), "label": label} for label, v in card.facts
    ]
    shown = {
        "title": slots.text(card.title),
        "facts": facts,
        "lines": [slots.text(line) for line in card.lines],
    }
    return {"question": text, "card": shown, "slots": dict(slots.labels)}, slots


def _words(gateway: Any, company_id: Any, text: str, card: tools.Card) -> str:
    """The model's words over the card, its slots filled by code. A sentence with a figure
    outside a slot is dropped; the numbers guard checks what's left against the card (second
    line)."""
    if gateway is None or card.empty:
        return ""
    inputs, slots = slotted(text, card)
    got = gateway.complete(company_id, *ANSWER, inputs)
    out = got.output if got.ok and isinstance(got.output, dict) else None
    said = whole(str((out or {}).get("answer") or ""), 1200)
    if not said:
        return ""
    allowed = json.dumps([text, inputs["card"]], ensure_ascii=False)
    kept, _ = keep_clean(
        said, slots, allowed=allowed, grounded_in={"question": text, "card": card.as_json()}
    )
    if not kept:
        return ""
    return plain_dates(_meaning(gateway, company_id, inputs, kept, card.as_json()))


def _meaning(
    gateway: Any, company_id: Any, inputs: dict[str, Any], said: str, card: dict[str, Any]
) -> str:
    """#120: a sentence whose direction or count contradicts the card ("rose" where the card's
    change is down, "Three checks ran" when five did) is dropped; the card stays. The call's
    log row says why. `card` is the computed card (`Card.as_json()`, its figures filled);
    `inputs` is what the model was sent (slotted), so the mark finds the call's row."""
    from othor.ai.guards import card_result, drop_contradictions

    kept, why = drop_contradictions(said, card_result(card))
    if why:
        guard = "dropped:" + ",".join(sorted(set(why)))
        mark_call(gateway, company_id, ANSWER, inputs, guard)
        log.info("model sentence dropped", extra={"prompt": ANSWER[0], "guard": guard})
    return kept


def mark_call(
    gateway: Any, company_id: Any, prompt: tuple[str, str], inputs: Any, guard: str
) -> None:
    """The call's log row (docs/06) gets the guard that changed its output; a call so marked is
    not reused from the cache."""
    import sqlalchemy as sa

    from othor.ai.gateway import input_hash
    from othor.ai.models import ModelCall
    from othor.core.tenancy import tenant_scope

    sf = getattr(gateway, "sf", None)
    if sf is None:
        return
    h = input_hash(prompt[0], prompt[1], inputs, [[], []])
    with sf() as s, tenant_scope(company_id):
        row = s.scalars(
            sa.select(ModelCall)
            .where(ModelCall.prompt_id == prompt[0], ModelCall.input_hash == h)
            .order_by(ModelCall.created_at.desc())
            .limit(1)
        ).first()
        if row is not None:
            row.guard_result = guard
            s.commit()


ISO_DAY = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def plain_dates(text: str) -> str:
    """A date the card carries as 2026-11-18 reads '18 Nov 2026' in the answer (#94: "Net
    revenue for 2026-10-01")."""
    import datetime as dt

    from othor.core import fmt

    def one(m: re.Match[str]) -> str:
        try:
            d = dt.date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return m[0]
        return fmt.day_month_year(d)

    return ISO_DAY.sub(one, text)


def _last_turn(s: Session, t: ChatThread) -> dict[str, Any]:
    """The last Othor AI turn's stored proposal (its focus and shape), {} when none. A turn
    still running (or lost) is passed over."""
    from othor.chat import service as chat

    for m in reversed(chat.messages(s, t)):
        if m.role == "ai":
            p = m.proposal or {}
            if p.get("kind") in (PENDING, LOST, STOPPED):
                continue
            return p if p.get("kind") == "turn" else {}
    return {}


PENDING, LOST = "pending", "lost"  # a turn still running (M43.7), one that never finished
STOPPED = "stopped"  # a turn the person stopped (0.43.2)


@dataclass
class Begun:
    """A question stored with Othor AI's placeholder, ready for the turn (`finish`)."""

    text: str
    message_id: Any  # the placeholder (kind "pending"), replaced by the turn when it is done
    history: tuple[dict[str, Any], ...]
    focus: dict[str, Any]
    last_shape: str


def begin(s: Session, t: ChatThread, text: str, *, now: dt.datetime | None = None) -> Begun | None:
    """The owner's line, and Othor AI's placeholder whose progress lines the panel polls while
    the turn runs ("Reading last night's results…"). None for an empty line."""
    from othor.chat import service as chat

    text = text.strip()[:500]
    if not text:
        return None
    hist = chat._history(s, t)
    last = _last_turn(s, t)
    s.add(ChatMessage(thread_id=t.id, role="user", text=text))
    s.flush()
    started = (now or dt.datetime.now(dt.UTC)).isoformat()
    ph = ChatMessage(
        thread_id=t.id,
        role="ai",
        text="",
        proposal={"kind": PENDING, "question": text, "progress": [], "started": started},
    )
    s.add(ph)
    s.flush()
    return Begun(text, ph.id, hist, dict(last.get("focus") or {}), str(last.get("shape") or ""))


def progress_writer(sf: Any, company_id: Any, message_id: Any) -> Any:
    """Each step's line onto the placeholder, in its own session (the poll reads it at once)."""
    from othor.core.tenancy import tenant_scope

    def say(doing: str, done: str) -> None:
        with sf() as s2, tenant_scope(company_id):
            m = Repo(s2).get(ChatMessage, message_id)
            if m is None:
                return
            p = dict(m.proposal or {})
            if p.get("kind") != PENDING:
                return
            p["progress"] = [*(p.get("progress") or []), [doing, done]]
            m.proposal = p
            s2.commit()

    return say


def stop(s: Session, message_id: Any) -> bool:
    """Stop (0.43.2): a turn still running is set aside; `finish` leaves it as it is."""
    m = Repo(s).get(ChatMessage, message_id)
    if m is None or (m.proposal or {}).get("kind") != PENDING:
        return False
    m.proposal = {**(m.proposal or {}), "kind": STOPPED}
    return True


def lose(s: Session, message_id: Any) -> None:
    """A turn that failed: its placeholder says so, with the question to ask again."""
    m = Repo(s).get(ChatMessage, message_id)
    if m is not None and (m.proposal or {}).get("kind") == PENDING:
        m.proposal = {**(m.proposal or {}), "kind": LOST}


def answer(
    s: Session,
    gateway: Any,
    tctx: tools.Ctx,
    t: ChatThread,
    text: str,
    *,
    actor: str,
    about: str = "",
) -> ChatMessage | None:
    """Chat 2.0 (0.43): one guided turn (`othor.chat.turn`), start to finish in this request:
    a guided answer, a draft, one clarifying question, or the honest limit with its step."""
    b = begin(s, t, text)
    if b is None:
        return None
    s.commit()  # the gateway logs each call in its own session
    return finish(s, gateway, tctx, t, b, actor=actor, about=about)


def finish(
    s: Session,
    gateway: Any,
    tctx: tools.Ctx,
    t: ChatThread,
    b: Begun,
    *,
    actor: str,
    about: str = "",
    progress: Any = None,
    page: str = "",
) -> ChatMessage | None:
    """The turn for a begun question; its placeholder becomes the answer (same place in the
    conversation). A change request with no draft tool for it is drafted in the Business Model
    chat, as since 0.26. `page` (0.43.3): the address it was asked from; code decides whether
    the question is about that page, another page (answered from it, linked "From <page> →")
    or the whole of last night (`othor.chat.scope`)."""
    from othor.chat import chips as chip_mod
    from othor.chat import scope as scope_mod
    from othor.chat import service as chat
    from othor.chat import turn as turn_mod

    sc = scope_mod.for_question(s, tctx.settings, tctx.today, b.text, page)

    turn = turn_mod.run(
        tctx,
        gateway,
        b.text,
        actor=actor,
        history=b.history,
        focus=b.focus,
        last_shape=b.last_shape,
        about=about,
        progress=progress,
        note=sc.note,
        page_tool=sc.tool,
    )
    turn.chips = chip_mod.not_asked(turn.chips, b.text)  # 0.43.3: never the question asked
    link = sc.link()
    if link is not None and not turn.short and turn.shape != "change":
        turn.links.insert(0, link)
    s.commit()  # the tools' audit events
    change = turn.shape == "change"
    if change:
        # context-aware (owner, 18 Nov 2026): a change asked for in Ask is drafted straight
        # away in the Business Model chat, to review and apply there
        from othor.chat import changes

        othread = chat.thread(s, "ontology")
        drafted = changes.draft(
            s, gateway, tctx.company, othread, b.text, actor=actor, today=tctx.today
        )
        has_set = drafted is not None and bool((drafted.proposal or {}).get("items"))
        turn.lead = (
            "I've drafted that as a change to your Business Model. Review it and apply."
            if has_set
            else CHANGE
        )
    proposal = turn.proposal()
    # 0.43.2: a card an earlier answer in this conversation showed is not shown again
    earlier = [
        dict(m.proposal or {})
        for m in chat.messages(s, t)
        if m.role == "ai" and m.id != b.message_id
    ]
    proposal = turn_mod.drop_seen(proposal, turn_mod.signatures(earlier))
    if change:
        proposal["change"] = True
    new = Repo(s).get(ChatMessage, b.message_id)
    if new is None:  # the placeholder went (the conversation was deleted meanwhile)
        return None
    s.refresh(new)
    if (new.proposal or {}).get("kind") == STOPPED:  # stopped meanwhile: left as it is
        return new
    steps = [str(x[1]) for x in ((new.proposal or {}).get("progress") or []) if len(x) > 1]
    if steps:
        proposal["steps"] = steps
    new.text = plain_dates(turn.text)
    new.proposal = proposal
    s.flush()
    record_event(
        s,
        actor=actor,
        action="othor_chat.asked",
        object_type="chat_thread",
        object_id=t.id,
        after={
            "tools": [x.get("tool") for x in turn.trace],
            "shape": turn.shape,
            "guard": turn.guard,
            "change": change,
            "scope": sc.kind,
            **({"page": sc.page} if sc.page else {}),
        },
    )
    return new
