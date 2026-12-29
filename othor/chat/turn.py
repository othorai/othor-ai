# SPDX-License-Identifier: Apache-2.0
"""One Othor AI turn in the chat (Chat 2.0, 0.43, M43.5): the guided-answer loop.

The owner's line → `chat_turn` v1 (kind answering) gets the context pack (names only), the tool
listing, the last turns and the focus, and returns one step: a tool call (name + arguments) or a
finished turn. A provider-neutral JSON loop through the one `ModelGateway` (every Any-model
provider; one log row per step, same cache, cap and guards), at most `MAX_STEPS` tool calls, then
it must answer with what it has.

Every turn is one of four shapes, checked by code before it is shown:
1. `answer`: a lead and at most one short paragraph, figures as slots filled from the tool
   results (rule 1), the evidence cards (table, chart), "How this was worked out", 1–3 chips.
2. `draft`: a draft tool's card (the owner applies it; rule 6).
3. `clarify`: one question with two to four choices built by code from the Business Model;
   never two in a row on the same point.
4. `cant` (and its `not_yet` form, plan 6e): what is missing in one sentence and the step that
   gets it; never "I can't" alone.
A finished reply that fits no shape is not shown: the turn retries once, then falls back to code's
words for that reason, with its step. Model text is never sliced: a long text is cut at its last
whole sentence by code.

Without a model (rule 4) the line is routed by code (number names, a few intent words, the
focus), the cards show with a first line written by code, and the chips are code's."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from othor.ai.slots import Slots, keep_clean, problems
from othor.chat import chips as chip_mod
from othor.chat import tools_registry as reg
from othor.tools import Card, Ctx, Refused

log = logging.getLogger(__name__)

TURN = ("chat_turn", "v1")
MAX_STEPS = 4
MAX_LEAD = 420  # characters; past it the text ends at its last whole sentence (no slicing)
MAX_STORY = 700
SHAPES = ("answer", "draft", "clarify", "cant", "not_yet", "change")
CANT_READ = "I can't read that right now."
NOTHING = (
    "I couldn't find that in what last night's run stored. Ask about a number, why it moved, a "
    "breakdown, a goal, or what Sweep found."
)


@dataclass
class Turn:
    shape: str
    lead: str = ""
    story: str = ""
    cards: list[dict[str, Any]] = field(default_factory=list)
    chips: list[dict[str, str]] = field(default_factory=list)
    clarify: dict[str, Any] | None = None
    draft: dict[str, Any] | None = None
    not_yet: dict[str, Any] | None = None
    focus: dict[str, Any] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)
    guard: str = ""
    worded: bool = True
    # 0.43.2 (the answer anatomy): quiet source links under the evidence, a short plain reply
    # (no evidence), the card the verdict's figures came from (an index into `cards`)
    links: list[dict[str, str]] = field(default_factory=list)
    short: bool = False
    evidence: int = 0
    # 0.50: a draft handed to its page (Dashboards): {kicker, title, rows, action, line, ...}
    handoff: dict[str, Any] | None = None

    @property
    def text(self) -> str:
        return "\n\n".join(x for x in (self.lead, self.story) if x)

    def proposal(self) -> dict[str, Any]:
        """What is stored with the message: the turn as shown (cards hold computed figures
        only, never rows), so a past conversation reopens exactly as it was. 0.43.2: each card
        once, never Big Picture pasted (a link instead), never an empty or bare card beside one
        with figures; `evidence` is the shown card the verdict used, `kicker` the subject."""
        ev = self.cards[self.evidence] if 0 <= self.evidence < len(self.cards) else None
        shown = shown_cards(self.cards)
        index = next((i for i, c in enumerate(shown) if c is ev), 0)
        links = [*self.links, *source_links(self.cards, shown[index] if shown else None)]
        out: dict[str, Any] = {
            "kind": "turn",
            "shape": self.shape,
            "lead": self.lead,
            "story": self.story,
            "cards": shown,
            "chips": self.chips,
            "focus": self.focus,
            "trace": self.trace,
            "guard": self.guard,
            "worded": self.worded,
            "evidence": index,
            "links": _unique_links(links),
            "short": self.short,
            "kicker": "" if self.short else kicker(self, shown[index] if shown else None),
        }
        for k in ("clarify", "draft", "not_yet", "handoff"):
            if getattr(self, k) is not None:
                out[k] = getattr(self, k)
        return out


# --- what a turn shows (0.43.2) ------------------------------------------------------------------

BIG_PICTURE = {"text": "From this morning's Big Picture", "url": "/home?panel=big-picture"}


def signature(c: dict[str, Any]) -> str:
    """One card's identity in a conversation: its tool, title and figures."""
    return json.dumps(
        [c.get("tool"), c.get("title"), c.get("facts"), c.get("table")],
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


def _has_figures(c: dict[str, Any]) -> bool:
    return bool(c.get("facts") or c.get("table") or c.get("lines") or c.get("chart"))


def shown_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cards a turn shows: Big Picture never (it is linked), each card once, a card that
    only says it has nothing ("There's no finished run yet") only when no other card has
    figures, a card with a title and nothing else never."""
    real = [c for c in cards if c.get("tool") != "big_picture"]
    some = any(_has_figures(c) for c in real)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in real:
        if not (_has_figures(c) or c.get("draft")) and (not c.get("empty") or some):
            continue
        sig = signature(c)
        if sig in seen:
            continue
        seen.add(sig)
        out.append(c)
    return out


def source_links(cards: list[dict[str, Any]], ev: dict[str, Any] | None) -> list[dict[str, str]]:
    """Big Picture as a link (never pasted); the evidence card's finding in Sweep."""
    out: list[dict[str, str]] = []
    if any(c.get("tool") == "big_picture" and not c.get("empty") for c in cards):
        out.append(dict(BIG_PICTURE))
    for ch in (ev or {}).get("chips") or []:
        if (ev or {}).get("tool") == "findings":
            break  # 0.43.3: its own "What to do next" opens the finding
        url = str(ch.get("url") or "") if isinstance(ch, dict) else ""
        if ch.get("kind") == "open" and url.startswith("/sweep/finding/"):
            out.append({"text": "Open the finding in Sweep", "url": url})
            break
    return out


def _unique_links(links: list[dict[str, str]]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for x in links:
        url = str(x.get("url") or "")
        ok = chip_mod.valid({"kind": "open", "text": str(x.get("text") or ""), "url": url}, set())
        if ok and all(y["url"] != url for y in out):
            out.append({"text": str(x["text"]), "url": url})
    return out


def signatures(proposals: list[dict[str, Any]]) -> set[str]:
    """Every card the earlier turns of a conversation showed."""
    return {signature(c) for p in proposals for c in (p or {}).get("cards") or []}


def drop_seen(p: dict[str, Any], seen: set[str]) -> dict[str, Any]:
    """A turn's proposal without the cards an earlier turn of the same conversation showed
    (0.43.2: the same card three times); the evidence index follows its card."""
    cards = list(p.get("cards") or [])
    if not cards or not seen:
        return p
    keep = [c for c in cards if signature(c) not in seen or c.get("draft")]
    if len(keep) == len(cards):
        return p
    i = int(p.get("evidence") or 0)
    ev = cards[i] if 0 <= i < len(cards) else None
    return {**p, "cards": keep, "evidence": next((n for n, c in enumerate(keep) if c is ev), 0)}


_FIGURE = re.compile(r"[₹$€£]|\d[\d,.]*\s*(?:%|L\b|Cr\b|K\b|M\b)")


def kicker(t: Turn, ev: dict[str, Any] | None) -> str:
    """The small caps subject above the verdict, by code: the number and the period
    ("Net revenue · Oct 2026"), a draft's kind ("New goal · Draft"); never a figure."""
    out = ""
    if t.not_yet and t.not_yet.get("kicker"):
        out = str(t.not_yet["kicker"])
    elif t.shape == "draft" and t.draft:
        out = f"{t.draft.get('title') or 'A change'} · Draft"
    elif ev is not None:
        title = str(ev.get("title") or "")
        name = str((ev.get("provenance") or {}).get("name") or "")
        when = title.split(" · ", 1)[1] if " · " in title else ""
        if ev.get("tool") == "why_changed" and name:
            out = f"{name} · {when}" if when else name
        elif ev.get("tool") == "findings":
            out = "What Sweep found"
        else:
            out = title
    return "" if _FIGURE.search(out) else out


def tidy(text: str) -> str:
    """Plain grammar once the slots are filled (0.43.2: "with a down ₹3.51 L", "31–60
    days's"): a change used as a noun reads "a fall of …" or "a rise of …"; a possessive on a
    name ending in s takes the apostrophe alone."""
    text = re.sub(r"\ban? down (?=\S)", "a fall of ", text)
    text = re.sub(r"\ban? up (?=[₹$€£+\d])", "a rise of ", text)
    return re.sub(r"(\bdays|\bmonths|\bweeks)'s\b", r"\1'", text)


# --- whole sentences -----------------------------------------------------------------------------

_SENT = re.compile(r"(?<=[.!?])\s+")


def whole(text: str, limit: int) -> str:
    """`text` cut at its last whole sentence within `limit` characters (never mid-word)."""
    text = text.strip()
    if len(text) <= limit:
        return text
    out = ""
    for s in _SENT.split(text):
        nxt = f"{out} {s}".strip()
        if len(nxt) > limit:
            break
        out = nxt
    return out


# --- the context pack ----------------------------------------------------------------------------


def pack(ctx: Ctx) -> dict[str, Any]:
    """The company in names only (plan section 2); a member's part of it, and no table
    names. Part 1's fuller pack (`othor.chat.context`) is used when it is in the tree; this small
    one keeps the loop working without it."""
    try:
        from othor.chat import context  # type: ignore[attr-defined]

        full = getattr(context, "pack", None)
        if callable(full):
            return dict(full(ctx))
    except ImportError:
        pass
    from othor.briefs.scope import viewer_keeps
    from othor.core import viewing
    from othor.tools.read import _rd

    rd = _rd(ctx)
    member = viewing.scope() is not None  # 0.61.17: a member's part, in names too
    bds = rd.spec.get("breakdowns", {})
    numbers = [
        {
            "key": k,
            "name": str(m.get("name") or k),
            "unit": str(m.get("unit") or ""),
            "breakdowns": [
                str((bds.get(b) or {}).get("name") or b) for b in m.get("breakdowns") or []
            ],
        }
        for k, m in sorted(rd.spec.get("metrics", {}).items())
        if m.get("status") in (None, "active", "needs_source")
        and viewer_keeps(rd.spec, "metric", k)
    ][:60]
    goals = [
        {"key": g["key"], "number": g.get("metric"), "by": str(g.get("by"))}
        for g in rd.spec.get("forecast", {}).get("goals", [])
        if viewer_keeps(rd.spec, "goal", g)
    ][:20]
    read = {} if member else rd.spec.get("read", {})
    tables = sorted({str(t.get("table")) for t in read.values()})[:80]
    return {
        "today": ctx.today.isoformat() if ctx.today else "",
        "fiscal_year_starts": int(getattr(ctx.company, "fiscal_year_start_month", 4) or 4),
        "numbers": numbers,
        "goals": goals,
        "tables": tables,
    }


# --- slots over the cards ------------------------------------------------------------------------


def slot_card(card: dict[str, Any], slots: Slots) -> dict[str, Any]:
    """A card as the model sees it: every figure a labelled slot, never a bare number."""
    facts = [
        {"slot": slots.new(str(v), f"{k}: {v}"), "label": str(k)}
        for k, v in card.get("facts") or []
    ]  # the facts first: {n1} is the card's headline figure
    out: dict[str, Any] = {"tool": card.get("tool"), "title": slots.text(str(card.get("title")))}
    out["facts"] = [{"label": slots.text(f["label"]), "slot": f["slot"]} for f in facts]
    out["lines"] = [slots.text(str(x)) for x in card.get("lines") or []]
    t = card.get("table")
    if t:
        cols = [str(c) for c in t.get("columns") or []]

        def cell(row: list[Any], i: int, v: Any) -> str:
            if i == 0:
                return slots.text(str(v))
            col = cols[i] if i < len(cols) else ""
            return slots.new(str(v), f"{row[0]} · {col}: {v}") if str(v) else ""

        out["table"] = {
            "columns": [slots.text(c) for c in cols],
            "lines": [[cell(r, i, v) for i, v in enumerate(r)] for r in t.get("lines") or []],
            "total": [cell(t["total"], i, v) for i, v in enumerate(t["total"])]
            if t.get("total")
            else None,
        }
        if t.get("rest"):  # #275: which row is the rest summed together (a flag, never one part)
            out["table"]["rest_row"] = {
                "name": slots.text(str(t["rest"])),
                "is": "the rest summed together, not one of them",
            }
    if card.get("empty"):
        out["empty"] = slots.text(str(card["empty"]))
    if card.get("draft"):
        d = card["draft"]
        out["draft"] = {
            "title": slots.text(str(d.get("title"))),
            "rows": [[slots.text(str(x)) for x in r] for r in d.get("rows") or []],
            "ok": bool(d.get("ok", True)),
        }
    return out


# --- the guards on the model's words -------------------------------------------------------------


def guarded(text: str, slots: Slots, cards: list[dict[str, Any]], question: str) -> tuple[str, int]:
    """The model's words with every sentence that breaks a slot rule, isn't grounded in the
    cards, or contradicts a card's direction or count dropped; the rest filled."""
    from othor.ai.guards import card_result, drop_contradictions

    if not text.strip():
        return "", 0
    kept, dropped = keep_clean(
        text, slots, allowed=question, grounded_in={"question": question, "cards": cards}
    )
    for c in cards:
        for one in (c, guard_card(c)):
            kept, why = drop_contradictions(kept, card_result(one))
            dropped += len(why)
    if any((c.get("table") or {}).get("rest") for c in cards):
        kept, n = drop_rest_as_one(kept)
        dropped += n
    return tidy(kept.strip()), dropped


# #275 (0.47): a sentence that reads the rest of a breakdown, summed, as one of its parts (a
# customer "named Other", "the Other customer", "Other is the largest")
_REST_AS_ONE = re.compile(
    r"(?:named|called|labell?ed|listed as|under)\s+[\"“']?Other\b"
    r"|[\"“']Other[\"”']"
    r"|\b(?:the|a|one)\s+Other\s+(?:customer|buyer|account|client|region|product|row|entry)"
    r"|\bOther\b\s+(?:is|was|carries|leads|tops|holds|sits|makes up|accounts for)\b",
)


def drop_rest_as_one(text: str) -> tuple[str, int]:
    """The text without a sentence that treats the rest summed as one customer (#275)."""
    bits = re.split(r"(?<=[.!?])(\s+)", text)  # sentences and the spaces between, kept
    out, n = [], 0
    for i in range(0, len(bits), 2):
        if _REST_AS_ONE.search(bits[i]):
            n += 1
            continue
        out.append(bits[i] + (bits[i + 1] if i + 1 < len(bits) else ""))
    return ("".join(out) if n else text), n


def guard_card(c: dict[str, Any]) -> dict[str, Any]:
    """The card's directions under the names a sentence uses, for the contradiction guard: a
    change fact under the number's own name, "Largest fall: South · down …" under South, and
    each table row's change under the row's name."""
    name = str((c.get("provenance") or {}).get("name") or "")
    facts: list[list[str]] = []
    for label, value in c.get("facts") or []:
        if str(label).startswith("Change on") and name:
            facts.append([name, str(value)])
        elif str(label) in ("Largest fall", "Largest gain") and " · " in str(value):
            part, _, move = str(value).partition(" · ")
            facts.append([part, move])
    t = c.get("table") or {}
    if (t.get("columns") or [""])[-1] == "Change":
        for r in t.get("lines") or []:
            v = str(r[-1])
            if v[:1] in ("+", "\u2212"):
                facts.append([str(r[0]), ("up " if v[0] == "+" else "down ") + v[1:]])
    return {"title": "", "facts": facts}


def code_lead(card: dict[str, Any]) -> str:
    """The first line code writes when the model's lead is dropped or there's no model."""
    if card.get("empty"):
        return str(card["empty"])
    facts = card.get("facts") or []
    d = card.get("data") or {}
    if d.get("lead"):  # a list's own summary by code (0.43.3: never its first row again)
        return str(d["lead"])
    if card.get("tool") == "why_changed" and len(facts) >= 2:
        (label, value), (lab2, change) = facts[0], facts[1]
        out = f"{label}: {value}, {change} {lab2.removeprefix('Change ').strip()}."
        if d.get("largest_fall") and d.get("largest_gain"):
            f = next(v for k, v in facts if k == "Largest fall")
            g = next(v for k, v in facts if k == "Largest gain")
            out += f" Largest fall: {f}; largest gain: {g}."
        return out
    if facts:
        label, value = facts[0]
        return f"{label}: {value}."
    lines = card.get("lines") or []
    return str(lines[0]) if lines else str(card.get("title") or "Here's what I found.")


def _evidence(c: dict[str, Any]) -> bool:
    return not c.get("empty") and bool(c.get("facts") or c.get("table") or c.get("lines"))


def _offered(cards: list[dict[str, Any]], tools: set[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for c in cards:
        out += [x for x in c.get("chips") or [] if chip_mod.valid(x, tools)]
    return chip_mod.pick(out, tools, want=12)


DEFAULT_CHIPS = [
    chip_mod.ask("How did we do last month?", "why_changed"),
    chip_mod.ask("What did Sweep find?", "findings"),
    chip_mod.open_("Open the Business Model", "/ontology"),
]


# --- progress lines (M43.7) ---------------------------------------------------------------------

# A line while a turn runs, shown through the panel's 1-second poll: (doing, done). Built by code
# from the tool's name and the number's name in the pack; never a model's words, never a figure.
Progress = Callable[[str, str], None]
READING = ("Reading last night's results…", "Read last night's results")
WORDING = ("Putting it into words…", "Put it into words")
# #266 (0.45): after a look the model may look again, so the line between looks says so plainly;
# "Putting it into words…" comes once, when the answer is being written
WEIGHING = ("Weighing what it shows…", "Weighed what it showed")


def _number_name(key: Any, pk: dict[str, Any]) -> str:
    k = str(key or "").strip()
    for n in pk.get("numbers") or []:
        if k and k in (n.get("key"), n.get("name")):
            return str(n.get("name") or k)
    return k.replace("_", " ").capitalize() if k else ""


def progress_words(tool: str, args: dict[str, Any], pk: dict[str, Any]) -> tuple[str, str]:
    """What a tool step is doing, in plain words: "Looking at Net revenue by region…"."""
    name = _number_name(args.get("metric") or args.get("goal"), pk)
    by = str(args.get("by") or "").replace("_", " ").strip()
    if tool == "why_changed" and name:
        return f"Looking at why {name} moved…", f"Looked at why {name} moved"
    if tool == "breakdown" and name:
        what = f"{name} by {by}" if by else f"{name} by its breakdowns"
        return f"Looking at {what}…", f"Looked at {what}"
    if tool == "compare" and name:
        return (
            f"Comparing {name} with an earlier period…",
            f"Compared {name} with an earlier period",
        )
    if tool == "definition" and name:
        return f"Reading how {name} is worked out…", f"Read how {name} is worked out"
    if tool == "goal_status":
        return "Checking where your goals are heading…", "Checked where your goals are heading"
    if tool == "findings":
        return "Reading what Sweep found…", "Read what Sweep found"
    if tool == "data_spy_why":
        return "Following the change to where it comes from…", "Followed the change"
    found = reg.lookup(tool)
    if found is not None and found.kind == "draft":
        return "Drafting the change…", "Drafted the change"
    return "Looking it up…", "Looked it up"


def _say(progress: Progress | None, line: tuple[str, str]) -> None:
    if progress is None:
        return
    try:
        progress(*line)
    except Exception:  # a progress line is never worth losing the turn over
        log.warning("progress line not stored", exc_info=True)


# --- the loop ------------------------------------------------------------------------------------


def run(
    ctx: Ctx,
    gateway: Any,
    question: str,
    *,
    actor: str,
    history: tuple[dict[str, Any], ...] = (),
    focus: dict[str, Any] | None = None,
    last_shape: str = "",
    about: str = "",
    progress: Progress | None = None,
    only: set[str] | None = None,
    note: str = "",
    page_tool: str = "",
) -> Turn:
    """`progress(doing, done)` is told each step as it starts (the panel's progress lines).
    `only`: the tools this turn may call (the hand-off from the Business Model, goal and
    Questions chats offers their draft tools alone). 0.43.3: `note` is the question's scope
    by code (`othor.chat.scope`: this page, another page; "" for the whole of last night) and
    `page_tool` the read tool for that page's stored results when code routes nothing."""
    focus = dict(focus or {})
    cid = ctx.company.id
    _say(progress, READING)
    if only is None:  # 0.43.2: what one sentence and a link answer, by code, model or not
        plain = short_turn(ctx, question, focus, history)
        if plain is not None:
            return plain
    if gateway is None or not _has_model(gateway, cid):
        return no_model(
            ctx,
            question,
            actor=actor,
            focus=focus,
            last_shape=last_shape,
            progress=progress,
            page_tool=page_tool,
        )
    tools = reg.names() if only is None else reg.names() & only
    slots = Slots()
    shown: list[dict[str, Any]] = []  # the cards as the model sees them
    cards: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    no_clarify = last_shape == "clarify"
    rejected = ""
    retried = False
    guard = "passed"
    pk = pack(ctx)
    listing = [x for x in reg.listing() if x["name"] in tools]
    out: dict[str, Any] | None = None
    ranges: list[set[str]] = []  # each card's own slots (the evidence is the one the lead used)
    asked: set[str] = set()  # each tool call made, by name and arguments
    repeats = 0
    wording = False  # "Putting it into words…" said (once)
    for _ in range(MAX_STEPS + 2):
        offered = _offered(cards, tools)
        inputs: dict[str, Any] = {
            "question": question
            + (f"\n\n({note})" if note else f"\n\n(Asked on {about})" if about else ""),
            "pack": pk,
            "focus": focus,
            "tools": listing,
            "steps": shown,
            "steps_left": max(0, MAX_STEPS - len(trace)),
            "chips": [{"n": i, "text": slots.text(c["text"])} for i, c in enumerate(offered)],
            "slots": dict(slots.labels),
            "no_clarify": no_clarify,
        }
        if rejected:
            inputs["rejected"] = rejected
        got = gateway.complete(cid, *TURN, inputs, history=history)
        out = got.output if got.ok and isinstance(got.output, dict) else None
        if out is None:
            guard = got.guard
            if not trace and only is not None:  # a hand-off: the chat's own reply stays
                return Turn("cant", focus=focus, trace=trace, guard=got.guard, worded=False)
            if not trace:  # the model is down before any step: code's routing (rule 4)
                t = no_model(
                    ctx,
                    question,
                    actor=actor,
                    focus=focus,
                    last_shape=last_shape,
                    progress=progress,
                    page_tool=page_tool,
                )
                t.guard = f"template:{got.guard}"
                return t
            break
        step = str(out.get("step") or "")
        if step == "tool":
            if len(trace) >= MAX_STEPS:
                rejected = "no tool calls are left: answer with what you have"
                if retried:
                    break
                retried = True
                continue
            name = str(out.get("tool") or "").strip()
            try:
                args = json.loads(str(out.get("args_json") or "{}"))
            except ValueError:
                args = {}
            args = keep_period(args if isinstance(args, dict) else {}, focus)
            same = json.dumps([name, args], sort_keys=True, default=str)
            if same in asked:  # 0.43.2: the same call again (it looped four times) isn't re-run
                repeats += 1
                if repeats > 1 or retried:
                    break
                shown.append({"tool": name, "repeat": REPEAT})
                rejected = REPEAT
                continue
            asked.add(same)
            trace.append({"tool": name, "args": args})
            if only is not None and name not in tools:  # not offered to this turn
                shown.append({"tool": name, "refused": "not a tool you can call here"})
                trace[-1]["refused"] = "not offered"
                continue
            _say(progress, progress_words(name, trace[-1]["args"], pk))
            try:
                card = reg.call(ctx, name, args if isinstance(args, dict) else {}, actor=actor)
            except Refused as e:
                if ctx.s is not None:
                    ctx.s.rollback()
                shown.append({"tool": name, "refused": str(e)})
                trace[-1]["refused"] = str(e)
                continue
            if ctx.s is not None:
                ctx.s.commit()  # the audit event first: the next step logs in its own session
            cj = card.as_json()
            done = _decided_by_code(ctx, card, cj, question, actor, trace, no_clarify)
            if done is not None:
                done.guard = guard
                return done
            cards.append(cj)
            before = set(slots.values)
            shown.append(slot_card(cj, slots))
            ranges.append(set(slots.values) - before)
            if cj.get("focus"):
                focus = {**focus, **cj["focus"]}
            _say(progress, WEIGHING)
            continue
        if step == "answer" and not wording:
            _say(progress, WORDING)
            wording = True
        turn, why = _finish(out, slots, cards, question, tools, focus, no_clarify, ctx, ranges)
        if turn is not None:
            turn.trace, turn.guard = trace, guard
            return turn
        if retried:
            break
        retried, rejected = True, why
    return _fallback(cards, tools, focus, trace, guard, question)


def keep_period(args: dict[str, Any], focus: dict[str, Any]) -> dict[str, Any]:
    """#267 (0.45): a month the model names that holds the period in focus means that period: a
    follow-up to an answer about the week of 19 Oct keeps that week (YYYY-MM picked the week
    holding 1 Oct, the week of 28 Sep)."""
    p = str(focus.get("period") or "")
    if len(p) != 10:
        return args
    out = dict(args)
    for k in ("period", "a"):
        v = str(out.get(k) or "")
        if len(v) == 7 and p.startswith(v):
            out[k] = p
    return out


def _has_model(gateway: Any, cid: Any) -> bool:
    has = getattr(gateway, "has_model", None)
    return bool(has(cid, TURN[0])) if callable(has) else True


def _decided_by_code(
    ctx: Ctx,
    card: Card,
    cj: dict[str, Any],
    question: str,
    actor: str,
    trace: list[dict[str, Any]],
    no_clarify: bool,
) -> Turn | None:
    """Cards whose turn is code's alone: a draft, the "not available yet" reply, and a word
    that fits several numbers (one clarifying question)."""
    data = cj.get("data") or {}
    if data.get("not_yet"):
        return not_yet_turn(cj, trace)
    if cj.get("draft") and not data.get("not_yet"):
        d = cj["draft"]
        return Turn(
            "draft",
            lead=str(d.get("lead") or ""),
            cards=[cj],
            draft=d,
            chips=chip_mod.pick(_said_chips(cj), reg.names()),
            focus=dict(cj.get("focus") or {}),
            trace=trace,
            worded=False,
        )
    if data.get("ambiguous"):
        choices = data["ambiguous"]
        if no_clarify:  # never two questions in a row: the first reading, said plainly
            name = trace[-1]["tool"]
            args = {**trace[-1]["args"], _metric_arg(name): choices[0]["key"]}
            try:
                again = reg.call(ctx, name, args, actor=actor).as_json()
            except Refused:
                return None
            t = answer_from_code([again], question, trace)
            t.lead = f"Taking {choices[0]['name']}. " + t.lead
            return t
        return clarify_turn(question, choices, trace)
    return None


def _said_chips(cj: dict[str, Any]) -> list[dict[str, str]]:
    """A draft's chips; part 1's "say" chips (words the owner can answer with, built by code)
    become ask chips that post those words back to the same tool."""
    out = []
    for c in cj.get("chips") or []:
        if isinstance(c, dict) and c.get("kind") == "say" and c.get("say"):
            out.append({"kind": "ask", "text": str(c["say"]), "tool": str(cj.get("tool") or "")})
        elif isinstance(c, dict):
            out.append(c)
    return out


def _metric_arg(tool: str) -> str:
    return "goal" if tool == "goal_status" else "metric"


def _finish(
    out: dict[str, Any],
    slots: Slots,
    cards: list[dict[str, Any]],
    question: str,
    tools: set[str],
    focus: dict[str, Any],
    no_clarify: bool,
    ctx: Ctx,
    ranges: list[set[str]] | None = None,
) -> tuple[Turn | None, str]:
    """The model's finished turn, checked by code: (the turn, "") or (None, why it can't show)."""
    step = str(out.get("step") or "")
    if step == "change":
        return Turn("change", focus=focus), ""
    offered = _offered(cards, tools)
    picked = [
        offered[i] for i in out.get("next") or [] if isinstance(i, int) and 0 <= i < len(offered)
    ]
    if step == "clarify":
        if no_clarify:
            return None, "you asked a question last turn: answer with your best reading now"
        q = str(out.get("question") or "").strip()
        keys = [str(k) for k in out.get("choices") or []]
        names = {n["key"]: n["name"] for n in pack(ctx).get("numbers", [])}
        good = [{"key": k, "name": names[k]} for k in dict.fromkeys(keys) if k in names]
        if not q or problems(q, slots, question) or not 2 <= len(good) <= 4:
            return None, "a question needs two to four number keys from the pack as choices"
        t = clarify_turn(question, good, [])
        t.lead = whole(slots.fill(q)[0], MAX_LEAD)
        return t, ""
    if step == "cant":
        missing, _ = guarded(str(out.get("missing") or ""), slots, cards, question)
        steps = chip_mod.pick(picked or offered or DEFAULT_CHIPS, tools)
        if not missing or not steps:
            return None, "say what is missing in one sentence and pick a next step"
        return Turn(
            "cant",
            lead=whole(missing, MAX_LEAD),
            cards=[c for c in cards if _evidence(c)],
            chips=steps,
            focus=focus,
        ), ""
    if step == "answer":
        ev = [c for c in cards if _evidence(c)]
        if not ev:
            return None, "an answer needs a tool's card: call a tool first"
        lead, _ = guarded(str(out.get("lead") or ""), slots, cards, question)
        story, _ = guarded(str(out.get("story") or ""), slots, cards, question)
        worded = bool(lead)
        pick = 0
        if lead:
            pick = evidence_of(
                str(out.get("lead") or ""), str(out.get("story") or ""), cards, ev, ranges or []
            )
        if not lead:
            lead, story = code_lead(ev[0]), ""
        return (
            Turn(
                "answer",
                lead=whole(lead, MAX_LEAD),
                story=whole(story, MAX_STORY),
                cards=ev,
                chips=chip_mod.pick(picked + offered or DEFAULT_CHIPS, tools),
                focus=focus,
                worded=worded,
                evidence=pick,
            ),
            "",
        )
    return None, "return one of the steps"


def evidence_of(
    lead: str,
    story: str,
    cards: list[dict[str, Any]],
    ev: list[dict[str, Any]],
    ranges: list[set[str]],
) -> int:
    """The index in `ev` of the card whose slots the lead used most (then the story's), so the
    evidence supports the verdict (0.43.2: South's ₹ fall was "evidenced" by an Active
    customers table); 0 when the words used none."""
    from othor.ai.slots import used

    lu, su = used(lead), used(story)
    best, score = 0, (0, 0)
    for i, c in enumerate(ev):
        n = next((k for k, x in enumerate(cards) if x is c), -1)
        mine = ranges[n] if 0 <= n < len(ranges) else set()
        got = (len(lu & mine), len(su & mine))
        if got > score:
            best, score = i, got
    return best


def _fallback(
    cards: list[dict[str, Any]],
    tools: set[str],
    focus: dict[str, Any],
    trace: list[dict[str, Any]],
    guard: str,
    question: str,
) -> Turn:
    """No shape held after a retry: the cards with code's words, or the honest limit with a
    step (never a blank, never "I can't" alone)."""
    ev = [c for c in cards if _evidence(c)]
    if ev:
        t = answer_from_code(ev, question, trace)
        t.focus, t.guard = {**focus, **t.focus}, guard or "fallback"
        return t
    return Turn(
        "cant",
        lead=NOTHING,
        chips=chip_mod.pick(DEFAULT_CHIPS, tools),
        focus=focus,
        trace=trace,
        guard=guard or "fallback",
        worded=False,
    )


# --- turns built by code -------------------------------------------------------------------------


def answer_from_code(
    cards: list[dict[str, Any]], question: str, trace: list[dict[str, Any]]
) -> Turn:
    tools = reg.names()
    ev = [c for c in cards if _evidence(c)]
    if not ev:
        c = cards[0] if cards else {}
        return Turn(
            "cant",
            lead=str(c.get("empty") or NOTHING),
            chips=chip_mod.pick((c.get("chips") or []) + DEFAULT_CHIPS, tools),
            focus=dict(c.get("focus") or {}),
            trace=trace,
            worded=False,
        )
    focus: dict[str, Any] = {}
    for c in ev:
        focus.update(c.get("focus") or {})
    return Turn(
        "answer",
        lead=code_lead(ev[0]),
        cards=ev,
        chips=chip_mod.pick(_offered(ev, tools) or DEFAULT_CHIPS, tools),
        focus=focus,
        trace=trace,
        worded=False,
    )


def clarify_turn(question: str, choices: list[dict[str, str]], trace: list[dict[str, Any]]) -> Turn:
    """One question, its choices as chips (each posts the number's name), "Something else" to
    type. The question being answered is kept in the focus, so the choice completes it."""
    names = [c["name"] for c in choices[:4]]
    return Turn(
        "clarify",
        lead="Which one do you mean?",
        clarify={
            "question": question,
            "choices": [{"key": c["key"], "text": c["name"]} for c in choices[:4]],
        },
        chips=[chip_mod.ask(n, "metric") for n in names],
        focus={"pending": question},
        trace=trace,
        worded=False,
    )


def not_yet_turn(card: dict[str, Any], trace: list[dict[str, Any]]) -> Turn:
    """Plan 6e, all code's: what stored results show, why the rest isn't there, the draft that
    adds it (when code could check it), next steps; no Run again, no live query."""
    ny = dict((card.get("data") or {}).get("not_yet") or {})
    ny.pop("more", None)  # 0.43.2: another number's breakdown is never shown in its place
    shown = [card] if (card.get("table") or card.get("facts")) else []
    lead = str(ny.pop("lead", "") or "") or (
        f"I don't have {ny.get('name')} by {str(ny.get('want') or '').lower()} yet."
    )
    return Turn(
        "not_yet",
        lead=lead,
        cards=shown,
        draft=card.get("draft"),
        not_yet={**ny, "why": ny.get("why", "")},
        chips=chip_mod.pick(card.get("chips") or [], reg.names()),
        focus=dict(card.get("focus") or {}),
        trace=trace,
        worded=False,
    )


# --- short plain replies (0.43.2) ----------------------------------------------------------------

REPEAT = "you already have this result: answer with it"


def short_turn(
    ctx: Ctx, question: str, focus: dict[str, Any], history: tuple[dict[str, Any], ...] = ()
) -> Turn | None:
    """A question one or two sentences and a link answer (contact details, how to add someone
    to a brief): code's words, no card, no model."""
    from othor.chat import short

    earlier = " ".join(str(h.get("content") or "") for h in history if h.get("role") == "user")
    got = short.reply(ctx, question, earlier)
    if got is None:
        return None
    return Turn(
        "cant",
        lead=got.text,
        focus=focus,
        guard="code:short",
        worded=False,
        links=list(got.links),
        short=got.handoff is None,
        handoff=got.handoff,
    )


# --- without a model (rule 4) --------------------------------------------------------------------

_WORDS = {
    "definition": re.compile(
        r"worked out|defin|calculat|come from|comes from|which source|\breads?\b", re.I
    ),
    "goal_status": re.compile(r"\bgoal|\btarget|\breach\b|\bhit\b|on track", re.I),
    "compare": re.compile(r"compar|last year|\bversus\b|\bvs\.?\b", re.I),
    "breakdown": re.compile(
        r"\bby ([a-z][a-z ]{1,30}?)(?:\s+(?:for|in|this|last|over)\b|[?.!,]|$)", re.I
    ),
    "why_changed": re.compile(
        r"\bwhy\b|\bfell\b|\bdrop|\brose\b|\bchange|how did|happen|\bdown\b|\bup\b", re.I
    ),
}
_STOP = {
    "what",
    "show",
    "with",
    "this",
    "that",
    "much",
    "many",
    "have",
    "does",
    "from",
    "last",
    "month",
    "week",
    "year",
    "today",
    "about",
    "your",
    "there",
}


def _named(ctx: Ctx, text: str) -> tuple[Any | None, list[Any]]:
    """The number the line names (longest name first), else the numbers one of its words fits
    when that word fits several (to ask which)."""
    from othor.tools.answers import _numbers

    low = text.lower()
    recs = _numbers(ctx)
    for r in sorted(recs, key=lambda r: -len(str(r.body.get("name") or r.key))):
        name = str(r.body.get("name") or "").lower()
        if (name and re.search(rf"\b{re.escape(name)}\b", low)) or re.search(
            rf"\b{re.escape(r.key)}\b", low
        ):
            return r, []
    for w in re.findall(r"[a-z]{4,}", low):
        if w in _STOP:
            continue
        hits = [r for r in recs if re.search(rf"\b{w}", str(r.body.get("name") or "").lower())]
        if len(hits) > 1:
            return None, hits
    return None, []


def route(
    ctx: Ctx, question: str, focus: dict[str, Any]
) -> tuple[str | None, dict[str, Any], list[Any]]:
    """(tool, args, numbers to ask between) by code: a named number and an intent word; else a
    read tool's own keywords; else the focus's number."""
    from othor import tools

    rec, near = _named(ctx, question)
    key = rec.key if rec is not None else None
    intent = next((k for k, rx in _WORDS.items() if rx.search(question)), None)
    if key is None:
        legacy = tools.match(question)
        if legacy is not None and intent not in ("definition", "compare", "breakdown"):
            # 0.47: a tool that reads the owner's question (Data Spy's Why?) gets it, by code
            want = (tools.REGISTRY[legacy].args_schema or {}).get("required") or []
            return legacy, ({"question": question[:300]} if "question" in want else {}), []
        if near:
            return None, {}, near
        key = focus.get("metric")
        if key is None:
            return (intent, {}, []) if intent == "goal_status" else (None, {}, [])
    if intent == "goal_status":
        return "goal_status", {"goal": key}, []
    if intent == "definition":
        return "definition", {"metric": key}, []
    if intent == "compare":  # #267 (0.45): the period of the answer it follows, unless named
        return (
            "compare",
            {
                "metric": key,
                **({"by": focus["by"]} if focus.get("by") else {}),
                **(
                    {"a": focus["period"]}
                    if focus.get("period") and key == focus.get("metric")
                    else {}
                ),
            },
            [],
        )
    m = _WORDS["breakdown"].search(question)
    if intent == "breakdown" and m:
        return "breakdown", {"metric": key, "by": m.group(1).strip()}, []
    return (
        "why_changed",
        {
            "metric": key,
            **({"period": focus["period"]} if focus.get("period") and rec is None else {}),
        },
        [],
    )


def no_model(
    ctx: Ctx,
    question: str,
    *,
    actor: str,
    focus: dict[str, Any],
    last_shape: str = "",
    progress: Progress | None = None,
    page_tool: str = "",
) -> Turn:
    """The turn without a model: code routes, the card shows with code's first line, the chips
    are code's. Never a blank: what can't be read says so and offers the pages that can.
    `page_tool` (0.43.3): a question about a page that names nothing code routes is answered
    from that page's stored results."""
    q = question
    if last_shape == "clarify" and focus.get("pending"):
        q = f"{focus['pending']} {question}"  # the choice completes the question asked
    name, args, near = route(ctx, q, focus)
    # #260 (0.46): Othor AI's own "From last night" questions are answered from the finding they
    # name, never a "Which one do you mean?" about a word in its title
    from othor.chat import suggest

    fp = suggest.asked_finding(ctx.s, ctx.today, question)
    if fp is not None and "finding" in reg.names():
        name, args, near = "finding", {"fingerprint": fp}, []
    if name is None and not near and page_tool and page_tool in reg.names():
        name, args = page_tool, {}
    trace: list[dict[str, Any]] = []
    if near and last_shape != "clarify":
        return clarify_turn(
            q, [{"key": r.key, "name": str(r.body.get("name") or r.key)} for r in near], trace
        )
    if name is None:
        return Turn(
            "cant",
            lead=f"{CANT_READ} {NOTHING.split('. ', 1)[1]}",
            chips=chip_mod.pick(DEFAULT_CHIPS, reg.names()),
            focus=focus,
            guard="template:no-model",
            worded=False,
        )
    trace.append({"tool": name, "args": args})
    if progress is not None:
        _say(progress, progress_words(name, args, pack(ctx)))
    try:
        card = reg.call(ctx, name, args, actor=actor)
    except Refused as e:
        return Turn(
            "cant",
            lead=f"I couldn't look that up: {e}.",
            chips=chip_mod.pick(DEFAULT_CHIPS, reg.names()),
            focus=focus,
            trace=trace,
            guard="template:no-model",
            worded=False,
        )
    cj = card.as_json()
    data = cj.get("data") or {}
    if data.get("not_yet"):
        t = not_yet_turn(cj, trace)
    elif data.get("ambiguous"):
        t = clarify_turn(q, data["ambiguous"], trace)
    elif cj.get("draft"):
        t = Turn(
            "draft",
            lead=str(cj["draft"].get("lead") or ""),
            cards=[cj],
            draft=cj["draft"],
            chips=chip_mod.pick(_said_chips(cj), reg.names()),
            trace=trace,
            worded=False,
        )
    else:
        t = answer_from_code([cj], q, trace)
        if not t.focus:
            t.focus = focus
        if not tools_worded(name) and cj.get("lines") and t.shape == "answer":
            t.lead = str(cj["lines"][0])
    t.guard = "template:no-model"
    return t


def tools_worded(name: str) -> bool:
    tool = reg.lookup(name)
    return tool is None or tool.worded
