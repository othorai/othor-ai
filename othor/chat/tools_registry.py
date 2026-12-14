# SPDX-License-Identifier: Apache-2.0
"""The chat's tools (Chat 2.0, 0.43): one registry for the answer loop, read and draft alike.

It is a thin face on the one gate, `othor.tools` (role, schema, audit `tool.called`), so the MCP
server and the chat see the same tools and every call is audited the same way. A tool returns a
`Card`; a draft tool sets `Card.draft` to `Draft(...).as_json()` and writes nothing (rule 6): only
the owner's Apply writes, through `apply_draft` (or the draft's own route).

How another part plugs in (part 1's draft tools, catalogue_search):

    from othor.chat import tools_registry as reg
    from othor.tools import Card

    def _draft_goal(ctx, args) -> Card:
        d = reg.Draft(kind="goal", title="New goal", rows=[("Target", "", "₹5 Cr a month")],
                      lead="Here's a monthly goal beside your yearly one.", changes=[...])
        return Card("draft_goal", "New goal", draft=d.as_json())

    reg.register_draft("draft_goal", "Drafts a goal ...", {schema}, _draft_goal)

`lead` is the sentence above the draft, built by code from the draft (never "is now" or "done").
`changes` are Business Model changes as `othor.ontology.service.put` takes them:
{"op": "put" | "retire", "type", "key", "body"}."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from othor import tools
from othor.tools import Card, Ctx, Refused, Tool

CHANGED = "This has changed since; ask again"

__all__ = [
    "Card",
    "Ctx",
    "Draft",
    "Refused",
    "apply_draft",
    "call",
    "listing",
    "lookup",
    "names",
    "register_draft",
    "register_read",
]


@dataclass
class Draft:
    """A draft change shown as a card with Apply and Edit. Every value is code's."""

    kind: str  # goal · rule · join · answer · add_breakdown · definition · …
    title: str  # "Change to Net revenue"
    rows: Sequence[tuple[str, ...]] = field(
        default_factory=list
    )  # (label, before, after[, "plain"])
    lead: str = ""  # the sentence above the card, built by code from the draft
    touches: list[str] = field(default_factory=list)  # "Your yearly ₹60 Cr goal stays."
    first: str = ""  # "after tonight's run" when its figures need the night
    changes: list[dict[str, Any]] = field(default_factory=list)
    ok: bool = True  # False: shown, but Apply stays off (`why` says what is missing)
    why: str = ""
    # the Business Model version the draft was checked against: Apply refuses it once the
    # Business Model has moved on ("This has changed since; ask again")
    version: int | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "title": self.title,
            "rows": [list(r) for r in self.rows],
            "lead": self.lead,
            "touches": list(self.touches),
            "first": self.first,
            "changes": [dict(c) for c in self.changes],
            "ok": self.ok,
            "why": self.why,
            "version": self.version,
            # the conversations column marks "Draft waiting" (othor.chat.history.is_waiting)
            "state": "waiting" if self.ok else "blocked",
        }


def register_read(
    name: str,
    description: str,
    schema: dict[str, Any],
    run: Callable[[Ctx, dict[str, Any]], Card],
    keywords: tuple[str, ...] = (),
) -> Tool:
    return tools.register(Tool(name, description, schema, run, keywords, kind="read"))


def register_draft(
    name: str,
    description: str,
    schema: dict[str, Any],
    run: Callable[[Ctx, dict[str, Any]], Card],
    keywords: tuple[str, ...] = (),
) -> Tool:
    return tools.register(Tool(name, description, schema, run, keywords, kind="draft"))


def lookup(name: str) -> Tool | None:
    tools._load()
    return tools.REGISTRY.get(name)


def names() -> set[str]:
    tools._load()
    return set(tools.REGISTRY)


def listing() -> list[dict[str, Any]]:
    """What the model sees: names, kinds, descriptions and schemas (never a row)."""
    from othor.core import viewing

    tools._load()
    member = viewing.current() is not None  # 0.49: a member's model sees their tools only
    return [
        {**t, "kind": tools.REGISTRY[t["name"]].kind}
        for t in tools.listing()
        if t["name"] in tools.REGISTRY and (not member or t["name"] in tools.MEMBER_TOOLS)
    ]


def call(ctx: Ctx, name: str, args: Any, *, actor: str, role: str = "admin") -> Card:
    """Through the one gate (raises Refused before anything runs when it isn't allowed)."""
    return tools.call(ctx, name, args, actor=actor, role=role, via="chat")


def apply_draft(
    s: Session, company: Any, draft: dict[str, Any], *, actor: str, reason: str = ""
) -> Any:
    """The owner's Apply of a draft's Business Model changes: one new version, compiled, an
    event per change (by `service.apply`) with `drafted_by: othor_ai`. Returns the version
    (None when nothing changed). Refuses a draft code marked not ok."""
    from othor.core.events import record_event
    from othor.ontology import service
    from othor.ontology.compiler import compile_version

    if not draft.get("ok", True):
        raise Refused(str(draft.get("why") or "this draft can't be applied yet"))
    if draft.get("state") == "applied":
        raise Refused("this draft is already applied")
    if draft.get("version") is not None and draft["version"] != service.current_number(s):
        raise Refused(CHANGED)
    changes = [
        service.put(str(c["type"]), str(c["key"]), dict(c.get("body") or {}))
        if c.get("op", "put") == "put"
        else service.retire(str(c["type"]), str(c["key"]))
        for c in draft.get("changes") or []
    ]
    if not changes:
        raise Refused("this draft has nothing to apply")
    v = service.apply(
        s,
        changes,
        actor=actor,
        reason=reason or str(draft.get("title") or "Applied from Othor AI chat"),
        source_ref={"kind": "chat", "drafted_by": "othor_ai"},
    )
    record_event(
        s,
        actor=actor,
        action="chat.draft_applied",
        object_type="ontology_version",
        object_id=str(getattr(v, "number", "") or "none"),
        after={"kind": draft.get("kind"), "title": draft.get("title"), "drafted_by": "othor_ai"},
    )
    if v is not None:
        compile_version(s, company, actor=actor)
    return v
