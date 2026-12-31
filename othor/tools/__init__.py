# SPDX-License-Identifier: Apache-2.0
"""What Othor AI knows, as read-only tools (0.26, M26.6; built MCP-ready for 0.27).

One registry: each `Tool` has a name, a plain description, a JSON schema for its arguments and
`run(ctx, args) -> Card`. A `Card` is computed facts (formatted by code), a few plain lines and
where they came from (the run, the spec's hash, the Business Model version). Tools read what the
night already computed and stored; none reads a source live, none writes.

Every call goes through one gate, `call`: the caller's company scope and role (admins only for
now), the arguments checked against the schema (nothing else passes), then the tool, then an
audit event `tool.called` (who, which tool, the arguments, the run, and from where: `chat` now,
`mcp` from 0.27). The in-app chat calls only through it; the MCP server will too."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from othor.core.events import record_event


@dataclass
class Card:
    tool: str
    title: str
    facts: list[tuple[str, str]] = field(default_factory=list)  # (label, value) by code
    lines: list[str] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)
    empty: str = ""  # what to say when there's nothing to show
    # 2.1 (External Signals): one-click actions the chat shows under the card, each {"text",
    # "why", "label", "url"}: a POST to the app's own route; the owner's click is the apply
    actions: list[dict[str, str]] = field(default_factory=list)
    # Chat 2.0 (0.43): the evidence a guided answer shows, all computed by code. `table`:
    # {"columns": [..], "lines": [[..], ..], "total": [..] | None}; `chart`: a ChartSpec's
    # `to_dict()` (drawn by render_svg in the view, never in a template); `chips`: next steps
    # (othor.chat.chips); `focus`: {"metric", "period", "by"} for follow-ups; `draft`: a draft
    # change (othor.chat.tools_registry.Draft.as_json()), applied only by the owner; `data`:
    # machine-readable facts the turn's checks read (never shown as is)
    table: dict[str, Any] | None = None
    chart: dict[str, Any] | None = None
    chips: list[dict[str, str]] = field(default_factory=list)
    focus: dict[str, str] = field(default_factory=dict)
    draft: dict[str, Any] | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tool": self.tool,
            "title": self.title,
            "facts": [list(f) for f in self.facts],
            "lines": list(self.lines),
            "provenance": dict(self.provenance),
            "empty": self.empty,
        }
        if self.actions:
            out["actions"] = [dict(a) for a in self.actions]
        for k in ("table", "chart", "draft"):
            if getattr(self, k) is not None:
                out[k] = getattr(self, k)
        for k in ("chips", "focus", "data"):
            if getattr(self, k):
                out[k] = getattr(self, k)
        return out


@dataclass(frozen=True)
class Ctx:
    """What a tool may use: the session (inside the company's tenant scope), the settings, the
    company and today."""

    s: Session
    settings: Any
    company: Any
    today: Any


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_schema: dict[str, Any]
    run: Callable[[Ctx, dict[str, Any]], Card]
    keywords: tuple[str, ...] = ()  # the chat without a model matches a question by these
    # False (2.1): the chat says the card's own first line, from code, instead of a model's words
    # (a card whose rows already say everything; no repeat, no tokens)
    worded: bool = True
    # Chat 2.0: "read" (reads what the night stored) or "draft" (returns a draft in `Card.draft`;
    # nothing is written until the owner applies it, rule 6)
    kind: str = "read"


REGISTRY: dict[str, Tool] = {}
ROLES = frozenset({"admin"})  # who may call (0.27: per-user keys, admins first)
# Members 2.0 (0.49): what a member's chat may call. Each reads the stored night through the
# loaders that filter by the member's view (`othor.core.viewing`); the rest (the Audit log, the
# sources' catalogue, Home's questions, System Health, Big Picture, plug-ins' tools) are admins'.
# A draft a member makes goes to the admins' To review when they press Send
# (othor.chat.from_member).
MEMBER_TOOLS = frozenset(
    {
        "brief",
        "breakdown",
        "compare",
        "definition",
        "finding",
        "findings",
        "goal_status",
        "metric",
        "numbers",
        "why_changed",
        "draft_goal",
    }
)
OUTSIDE = "that isn't part of what you cover"


class Refused(ValueError):
    """The call didn't pass the gate; the message is plain."""


def register(tool: Tool) -> Tool:
    REGISTRY[tool.name] = tool
    return tool


def listing() -> list[dict[str, Any]]:
    """The tools as a model or an MCP client sees them: names, descriptions, schemas."""
    _load()
    return [
        {"name": t.name, "description": t.description, "args_schema": t.args_schema}
        for t in sorted(REGISTRY.values(), key=lambda t: t.name)
    ]


def check_args(schema: dict[str, Any], args: Any) -> dict[str, Any]:
    """A small JSON-schema check (object, properties of type string / integer / boolean, enum,
    minimum / maximum, maxLength, required, no extra properties). Raises Refused."""
    if not isinstance(args, dict):
        raise Refused("the arguments must be an object")
    props: dict[str, Any] = schema.get("properties") or {}
    extra = set(args) - set(props)
    if extra and schema.get("additionalProperties") is False:
        raise Refused(f"unknown argument {sorted(extra)[0]}")
    for name in schema.get("required") or []:
        if name not in args:
            raise Refused(f"{name} is needed")
    out: dict[str, Any] = {}
    for name, value in args.items():
        p = props.get(name) or {}
        kind = p.get("type")
        if kind == "string":
            if not isinstance(value, str) or len(value) > int(p.get("maxLength", 200)):
                raise Refused(f"{name} must be a short text")
        elif kind == "integer":
            if isinstance(value, bool) or not isinstance(value, int):
                raise Refused(f"{name} must be a whole number")
            if ("minimum" in p and value < p["minimum"]) or (
                "maximum" in p and value > p["maximum"]
            ):
                raise Refused(f"{name} is out of range")
        elif kind == "boolean" and not isinstance(value, bool):
            raise Refused(f"{name} must be yes or no")
        if "enum" in p and value not in p["enum"]:
            raise Refused(f"{name} must be one of {', '.join(map(str, p['enum']))}")
        out[name] = value
    return out


def call(
    ctx: Ctx,
    name: str,
    args: Any,
    *,
    actor: str,
    role: str = "admin",
    via: str = "chat",
    extra: dict[str, Any] | None = None,
) -> Card:
    """The one gate. Raises Refused before anything runs when the call isn't allowed. `extra`
    goes into the audit row as well (0.27: the MCP key or grant a call came with)."""
    _load()
    from othor.core import viewing

    if viewing.current() is not None:  # Members 2.0: a member's view, whatever the caller said
        role = "member"
    if role == "member" and (via == "mcp" or viewing.current() is None):
        raise Refused("only an admin can ask this")  # a member's call needs their view (0.49)
    if role not in ROLES | {"member"}:
        raise Refused("only an admin can ask this")
    tool = REGISTRY.get(name)
    if tool is None:
        raise Refused(f"there's no tool called {name}")
    if tool.kind == "draft" and via == "mcp":  # 0.43: MCP stays read-only
        raise Refused(f"there's no tool called {name}")
    clean = check_args(tool.args_schema, args if args is not None else {})
    if role == "member":
        name, clean = _member_args(ctx, name, clean)
        tool = REGISTRY[name]
    card = tool.run(ctx, clean)
    if role == "member":  # the query and its source are an admin's to read (0.61.12)
        card.provenance = {k: v for k, v in card.provenance.items() if k not in ("sql", "reads")}
    record_event(
        ctx.s,
        actor=_who(actor, via, extra),
        action="tool.called",
        object_type="tool",
        object_id=name,
        after={
            "tool": name,
            "args": clean,
            "via": via,
            "run": card.provenance.get("run"),
            **(extra or {}),
        },
    )
    return card


def _member_args(ctx: Ctx, name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Members 2.0: a member's tool and its arguments, checked before it runs: one of
    MEMBER_TOOLS; a number they may see; a split by one of their `only` breakdowns. A number's
    whole-company figure they may not see is asked as their part of it instead (the number by
    their region: "metric" → "breakdown")."""
    from othor import figures
    from othor.briefs.scope import in_view, only_of
    from othor.core import viewing

    view = viewing.scope()
    if name not in MEMBER_TOOLS or view is None:
        raise Refused(OUTSIDE)
    spec = figures.latest_spec(ctx.s)
    metric = args.get("metric")
    if isinstance(metric, str) and metric:
        from othor.tools.answers import resolve

        rec, _near = resolve(ctx, metric)  # within the member's numbers only
        key = rec.key if rec is not None else None
        if key is None and _names_another(spec, view, metric):
            raise Refused(OUTSIDE)  # a number by its key or name, outside their part
        metric = key
        if key is not None:  # the number checked is the one the tool reads, never the word again
            args = {**args, "metric": key}
    only = only_of(view)
    by = args.get("by") or args.get("breakdown")
    if only and isinstance(by, str) and by:
        names = {
            k: str((b or {}).get("name") or k).lower()
            for k, b in (spec.get("breakdowns") or {}).items()
        }
        key = next((k for k, n in names.items() if by.lower() in (k.lower(), n)), by)
        if key not in only:
            raise Refused(OUTSIDE)
        return name, args
    if metric is not None and not in_view(view, "total", metric, spec):
        splits = (spec["metrics"].get(metric) or {}).get("breakdowns") or []
        by_ = next((b for b in only if b in splits), None)
        if by_ is None or name not in ("metric", "compare", "why_changed", "breakdown"):
            raise Refused(OUTSIDE)
        if name == "metric":
            return "breakdown", {"metric": metric, "by": by_}
        if "by" in (REGISTRY[name].args_schema.get("properties") or {}):
            return name, {**args, "by": by_}
    return name, args


def _names_another(spec: dict[str, Any], view: dict[str, Any], want: str) -> bool:
    """Whether `want` names (by key, name, or the start of a word in it, as the tools resolve
    it) any number outside the member's part: each tool resolves names its own way, so the gate
    refuses the words rather than trust every tool to filter."""
    import re

    from othor.briefs.scope import in_view

    w = want.strip().lower()
    word = re.compile(rf"\b{re.escape(w)}", re.I)
    for key, m in (spec.get("metrics") or {}).items():
        name = str((m or {}).get("name") or "")
        hit = (
            w in (key.lower(), name.lower())
            or word.search(name)
            or word.search(key.replace("_", " "))
        )
        if hit and not in_view(view, "metric", key, spec):
            return True
    return False


def _who(actor: str, via: str, extra: dict[str, Any] | None) -> str:
    """0.35: a call from the chat is Othor AI on the person's request; one from an AI app is
    that app's key (the Audit log reads both)."""
    from othor.core import actors

    if via == "mcp" and (extra or {}).get("key"):
        return actors.mcp(str((extra or {})["key"]))
    if via == "chat":
        return actors.othor_ai(actor)
    return actor


def match(question: str) -> str | None:
    """Without a model: the tool whose keywords the question names (first wins, by name)."""
    _load()
    low = question.lower()
    for t in sorted(REGISTRY.values(), key=lambda t: t.name):
        if any(k in low for k in t.keywords):
            return t.name
    return None


def _load() -> None:
    from othor.tools import answers, audit, read  # noqa: F401  (registers the read tools)
