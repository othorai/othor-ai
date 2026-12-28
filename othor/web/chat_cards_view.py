# SPDX-License-Identifier: Apache-2.0
"""A stored Chat 2.0 turn (`ChatMessage.proposal`, kind "turn") as the cards partial needs it
(`templates/components/chat_cards.html`). Charts are drawn here from their ChartSpec by
`render_svg` (never in a template); provenance becomes plain lines behind "How this was worked
out". Nothing is recomputed: a past conversation shows exactly what was stored."""

from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

from markupsafe import Markup

from othor.core.paths import is_local

CHART_SIZE = (560, 200)


def _svg(chart: dict[str, Any] | None) -> Markup | None:
    if not chart:
        return None
    from othor.charts.spec import ChartSpec, SpecError
    from othor.charts.svg import render_svg

    try:
        return Markup(render_svg(ChartSpec.from_dict(chart), CHART_SIZE))  # noqa: S704
    except (SpecError, KeyError, TypeError, ValueError):
        return None


def _run_day(pv: dict[str, Any]) -> str:
    from othor.core import fmt

    try:
        return fmt.day_month_year(dt.date.fromisoformat(str(pv.get("run_date"))))
    except ValueError:
        return ""


def provenance(card: dict[str, Any]) -> dict[str, Any] | None:
    """The summary line ("Net revenue · Business Model v2 · run of 1 Nov 2026") and the lines
    behind it: definition, where it reads from, the SQL, the checks, the parameters (rule 5).
    A member gets neither the SQL nor the source it reads (owner, 25 Dec 2026), as on a finding."""
    pv = dict(card.get("provenance") or {})
    if not pv:
        return None
    head = [str(pv["name"])] if pv.get("name") else []
    if pv.get("version"):
        head.append(f"Business Model v{pv['version']}")
    if pv.get("run_date"):
        head.append(f"night of {_run_day(pv)}")
    lines: list[tuple[str, str]] = []
    if pv.get("definition"):
        lines.append(("Counts", str(pv["definition"])))
    if pv.get("reads") and not _member():
        lines.append(("Reads", str(pv["reads"])))
    if pv.get("tests"):
        lines.append(("Tested by", ", ".join(str(t) for t in pv["tests"])))
    params = pv.get("params") or {}
    if params:
        lines.append(("Settings", ", ".join(f"{k} {v}" for k, v in sorted(params.items()) if v)))
    if pv.get("run"):  # the run's number for `othor replay`, behind the click only (rule 5)
        lines.append(("Night", f"{_run_day(pv)} · run {int(pv['run'])}"))
    if pv.get("spec"):
        lines.append(("Spec", str(pv["spec"])))
    return {
        "head": " · ".join(head),
        "lines": lines,
        "sql": "" if _member() else str(pv.get("sql") or ""),
    }


def card(c: dict[str, Any]) -> dict[str, Any]:
    t = c.get("table") or None
    return {
        "title": str(c.get("title") or ""),
        "facts": [tuple(f) for f in c.get("facts") or []] if not t else [],
        "lines": [str(x) for x in c.get("lines") or []],
        "table": t,
        "svg": _svg(c.get("chart")),
        "alt": str((c.get("chart") or {}).get("alt_text") or ""),
        "where": provenance(c),
        "empty": str(c.get("empty") or ""),
    }


def _member() -> bool:
    from othor.core import viewing

    return viewing.scope() is not None


def draft(d: dict[str, Any] | None, applied: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if not d:
        return None
    rows = []
    for r in d.get("rows") or []:
        label, before, after, how = [*map(str, r), "", "", "", ""][:4]
        added = ""
        if before and after.startswith(before + ", "):  # a list that grows: the new part bold
            added, after = after[len(before) + 2 :], before
        rows.append(
            {
                "label": label,
                "before": before,
                "after": after,
                "added": added,
                "plain": how == "plain",  # 0.43.3: a comparison that changes nothing
            }
        )
    if applied:  # the applied card keeps what changed: the first row, or the grown list
        rows = [r for i, r in enumerate(rows) if r["added"] or i == 0][:2]
    return {
        "kind": d.get("kind"),
        "title": d.get("title"),
        "rows": rows,
        "touches": list(d.get("touches") or []),
        "ok": bool(d.get("ok", True)) and d.get("state") != "stale",
        "why": str(d.get("why") or ""),
        "applied": applied,
        # Members 2.0: a member's Apply sends the draft to the admins' To review instead
        "sent": d.get("state") == "sent",
        "send": _member(),
        # part 1's drafts carry where Edit opens their chat in place (an app path only)
        "edit_url": str(d.get("edit_url") or "")
        if str(d.get("edit_url") or "").startswith("/")
        else "",
    }


def turn(p: dict[str, Any], message_id: Any = None) -> dict[str, Any] | None:
    """The partial's view of one stored turn; None for a message that isn't a Chat 2.0 turn."""
    if p.get("kind") != "turn":
        return None
    from othor.chat import stored

    # 0.43.2: stored answers read as words; a nothing-card beside figures, a bare title, gone
    cards = [card(c) for c in stored.shown(list(p.get("cards") or []))]
    ny = p.get("not_yet") or None
    applied = p.get("applied") or None
    return {
        "id": str(message_id or ""),
        "shape": p.get("shape"),
        "lead": str(p.get("lead") or ""),
        "story": str(p.get("story") or ""),
        "cards": cards,
        # the not-available-yet reply shows its cards side by side, one provenance line under
        "pair": bool(ny) and len(cards) > 1,
        "chips": [x for x in p.get("chips") or [] if isinstance(x, dict)],
        # 0.43.2: where a figure or report lives (Big Picture, the finding, Recipients)
        "links": [
            {"text": str(x["text"]), "url": str(x["url"])}
            for x in p.get("links") or []
            if isinstance(x, dict)
            and x.get("text")
            and str(x.get("url") or "").startswith("/")
            and not str(x.get("url") or "").startswith("//")
        ],
        "clarify": p.get("clarify") or None,
        "why": str((ny or {}).get("why") or ""),
        "draft": draft(p.get("draft"), applied),
        "lead_draft": str((p.get("draft") or {}).get("lead") or "") if ny else "",
        "ready": (
            f"{(ny or {}).get('name')} by {str((ny or {}).get('want') or '').lower()} will be "
            "ready after tonight's run."
            if ny and applied
            else ""
        ),
    }


# --- the answer, as a note from a senior analyst (0.43.2, owner 1 Dec 2026) ---------------------
#
# One Othor AI answer in the side panel (docs/07 "The answer"): a small caps kicker, the verdict
# (the answer's first sentence), the reason (the rest, figures in semibold), ONE piece of evidence
# (a figures row, a small table or one chart), the source links, the draft, "What to do next" and
# the quiet foot. Built from what was stored with the turn: nothing is recomputed, and an older
# conversation reads the same way. Every figure is the stored card's (rule 1).

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9₹“\"(*])")
_FIG = re.compile(r"^([+−-]?[₹$]?\d[\d.,]*%?\+?)\s+(Cr|L|K|lakh|crore|days?|d|m|x|metres)$")
NO_DATA = "No data yet"
# a next row's quiet line when the tool that answers it is all code knows (no figures, no model)
TOOL_LINE = {
    "why_changed": "What moved it, part by part",
    "breakdown": "Part by part",
    "compare": "The two periods side by side",
    "definition": "What it counts and where it comes from",
    "goal_status": "Where it's heading",
    "findings": "What Sweep found",
}
SHORT_MAX = 2  # sentences in a short reply
BIG_PICTURE = {"text": "From this morning's Big Picture", "url": "/home?panel=big-picture"}


def sentences(text: str) -> list[str]:
    """A text's sentences (the full stop in ₹1.35 never splits one)."""
    return [x for x in _SENTENCE.split((text or "").strip()) if x.strip()]


def verdict_and_reason(lead: str, story: str) -> tuple[str, str]:
    """The verdict is the lead's first sentence; the reason is the rest of the lead, then the
    story, each its own paragraph."""
    first, *rest = sentences(lead) or [""]
    reason = "\n\n".join(x for x in (" ".join(rest).strip(), (story or "").strip()) if x)
    return first, reason


def signature(c: dict[str, Any]) -> str:
    """What makes two cards the same card (none is shown twice in a conversation)."""
    return json.dumps(
        [c.get("tool"), c.get("title"), c.get("facts"), (c.get("table") or {}).get("lines")],
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )


_RAW = re.compile(r"\{'kind': '[^']*', 'text': '([^']*)'\}")


def clean(text: Any) -> str:
    """A stored line as it should read: a comparison stored before 0.43.2 as its raw dict
    ("Compared {'kind': 'history', 'text': '1 months of history'}") reads its text, and "1
    months" reads "1 month"."""
    out = _RAW.sub(lambda m: m.group(1), str(text))
    return re.sub(r"\b1 (month|week|day|year)s\b", r"1 \1", out)


def _has_evidence(c: dict[str, Any]) -> bool:
    if c.get("empty") or c.get("tool") == "big_picture":
        return False
    facts = [f for f in c.get("facts") or [] if len(f) > 1 and str(f[1]) != NO_DATA]
    t = c.get("table") or {}
    return bool(facts or t.get("lines") or c.get("chart") or c.get("lines"))


def _app_link(url: str) -> bool:
    return is_local(url)


def links(p: dict[str, Any]) -> list[dict[str, str]]:
    """The quiet source links under the evidence: the stored ones, and a report the turn read
    (the Big Picture), linked, never pasted."""
    out = [
        {"text": str(x.get("text") or ""), "url": str(x.get("url") or "")}
        for x in p.get("links") or []
        if isinstance(x, dict) and x.get("text") and _app_link(str(x.get("url") or ""))
    ]
    read_it = any(c.get("tool") == "big_picture" for c in p.get("cards") or [])
    if read_it and not any("Big Picture" in x["text"] for x in out):
        out.append(dict(BIG_PICTURE))
    return out


def _unit_words(chart: dict[str, Any]) -> str:
    """The chart's unit in words for the evidence's right-hand line ("₹ lakh")."""
    u = dict(chart.get("unit") or {})
    if u.get("type") == "currency":
        scale = {"cr": "crore", "l": "lakh", "b": "billions", "m": "millions", "k": "thousands"}
        code = str(u.get("code") or "INR").upper()
        sign = "₹" if code == "INR" else "$" if code == "USD" else code
        return f"{sign} {scale.get(str(u.get('scale') or ''), '')}".strip()
    return {"percent": "Percent", "days": "Days", "metres": "Metres"}.get(str(u.get("type")), "")


def figure(label: str, value: str) -> dict[str, str]:
    """One figure of the figures row: its label above, the figure with its unit small, a quiet
    line. "down ₹1.35 Cr" reads "−₹1.35 Cr"; in "South · down ₹1.35 Cr" South is the line."""
    v, _, rest = str(value).partition(" · ")
    note = ""
    if not re.search(r"\d", v) and rest:
        note, v, rest = v, rest, ""
    v = re.sub(r"^up ", "+", re.sub(r"^down ", "−", v.strip()))
    m = _FIG.match(v)
    num, unit = (m.group(1), m.group(2)) if m else (v, "")
    return {"label": str(label), "value": num, "unit": unit, "note": note or rest}


def _head(title: str) -> str:
    """A card's title as the evidence's caps label, up to its first comma ("Your numbers")."""
    return str(title or "").split(",", 1)[0].strip()


def evidence(c: dict[str, Any]) -> dict[str, Any] | None:
    """ONE piece of evidence from a card: its chart, else its table, else its facts (three or
    fewer as a figures row, more as a two-column table). "No data yet" goes to one quiet line."""
    if not _has_evidence(c):
        return None
    facts = [(clean(f[0]), clean(f[1])) for f in c.get("facts") or [] if len(f) > 1]
    nodata = [k for k, v in facts if v == NO_DATA]
    facts = [(k, v) for k, v in facts if v != NO_DATA]
    out: dict[str, Any] = {
        "head": _head(str(c.get("title") or "")),
        "right": "Last night's results",
        "nodata": f"No data yet: {', '.join(nodata)}." if nodata else "",
    }
    if c.get("chart"):
        svg = _svg(c["chart"])
        if svg is not None:
            out["right"] = _unit_words(c["chart"]) or out["right"]
            out.update(kind="chart", svg=svg, alt=str(c["chart"].get("alt_text") or ""))
            return out
    t = c.get("table") or {}
    if t.get("lines"):
        rows = []
        for r in t["lines"]:
            name, _, sub = clean(r[0]).partition(" · ")
            rows.append({"name": name, "sub": sub, "cells": [clean(x) for x in r[1:]]})
        out.update(
            kind="table",
            columns=[str(x) for x in t.get("columns") or []],
            rows=rows,
            total=[str(x) for x in t.get("total") or []],
        )
        return out
    if not facts:  # a card of lines (what Sweep found, today's briefs): one row each
        rows = [{"name": clean(x), "sub": "", "cells": []} for x in c.get("lines") or []]
        out.update(kind="table", columns=[out["head"]], rows=rows, total=[])
        return out
    if len(facts) <= 3:
        out.update(kind="figures", figures=[figure(k, v) for k, v in facts])
        return out
    rows = []
    for k, v in facts:
        val, _, sub = v.partition(" · ")
        rows.append({"name": k, "sub": sub.split(" · ", 1)[0], "cells": [val]})
    out.update(kind="table", columns=[out["head"] or "Number", "Value"], rows=rows, total=[])
    return out


def _pick(p: dict[str, Any], seen: set[str]) -> dict[str, Any] | None:
    """The card the verdict's figures come from (`evidence`, stored by the turn), else the first
    card with evidence; a card already shown earlier in the conversation is not shown again."""
    cards = [c for c in p.get("cards") or [] if isinstance(c, dict)]
    i = p.get("evidence")
    first = [cards[i]] if isinstance(i, int) and 0 <= i < len(cards) else []
    for c in first + cards:
        if _has_evidence(c) and signature(c) not in seen:
            return c
    return None


def kicker(p: dict[str, Any], card: dict[str, Any] | None) -> str:
    """The small caps subject: the turn's own, else the number and period the evidence is on."""
    if p.get("kicker"):
        return str(p["kicker"])
    if card is None:
        return ""
    name = str((card.get("provenance") or {}).get("name") or "")
    title = str(card.get("title") or "")
    when = title.rsplit(" · ", 1)[1] if " · " in title else ""
    if name:
        return f"{name} · {when}" if when and name not in when else name
    return _head(title)


def next_rows(chips: list[dict[str, Any]]) -> list[dict[str, str]]:
    """The chips as "What to do next" rows: Go to (a place in the app, opened in place) or Ask
    next (a question posted as the owner's next line), each with a quiet line."""
    from othor.web.othor_chat_view import page_name

    out = []
    for ch in chips:
        if not isinstance(ch, dict) or not ch.get("text"):
            continue
        line = str(ch.get("line") or "")
        if ch.get("kind") == "open":
            url = str(ch.get("url") or "")
            if not _app_link(url):
                continue
            path = url.split("?", 1)[0]
            line = line or ("The finding in Sweep" if "/finding/" in path else page_name(path))
            out.append(
                {"kind": "go", "k": "Go to", "text": str(ch["text"]), "line": line, "url": url}
            )
        elif ch.get("kind") == "here":
            url = str(ch.get("url") or "")
            if not _app_link(url):
                continue
            out.append(
                {"kind": "here", "k": "Do", "text": str(ch["text"]), "line": line, "url": url}
            )
        elif ch.get("kind") == "ask":
            line = line or TOOL_LINE.get(str(ch.get("tool") or ""), "")
            out.append({"kind": "ask", "k": "Ask next", "text": str(ch["text"]), "line": line})
    return out


def _draft_view(p: dict[str, Any]) -> dict[str, Any] | None:
    applied = p.get("applied") or None
    raw = dict(p.get("draft") or {})
    d = draft(raw or None, applied)
    if d is None:
        return None
    d["kicker"] = (
        "One step makes it possible" if p.get("not_yet") else "A change to your Business Model"
    )
    d["why_line"] = str(raw.get("why_line") or "")
    if not d["why_line"] and d["touches"]:
        d["why_line"], d["touches"] = d["touches"][0], d["touches"][1:]
    return d


def answer(
    p: dict[str, Any], message_id: Any = None, seen: set[str] | None = None
) -> dict[str, Any] | None:
    """The side panel's view of one stored turn; None for a message that isn't a turn. `seen`:
    the cards shown earlier in this conversation (none is shown twice); the shown one is added."""
    if p.get("kind") != "turn":
        return None
    from othor.chat.ask import plain_dates

    p = {
        **p,
        "lead": plain_dates(clean(p.get("lead") or "")),
        "story": plain_dates(clean(p.get("story") or "")),
    }
    seen = seen if seen is not None else set()
    card = _pick(p, seen)
    ev = evidence(card) if card is not None else None
    if card is not None:
        seen.add(signature(card))
    d = _draft_view(p)
    verdict, reason = verdict_and_reason(str(p.get("lead") or ""), str(p.get("story") or ""))
    lead_draft = str((p.get("draft") or {}).get("lead") or "")
    why_not = str((p.get("not_yet") or {}).get("why") or "")
    if why_not and why_not not in reason:  # the honest limit, in the reason
        reason = "\n\n".join(x for x in (reason, why_not) if x)
    if p.get("not_yet") and d is not None and not d["applied"] and lead_draft:
        reason = "\n\n".join(x for x in (reason, lead_draft) if x)
    shape = str(p.get("shape") or "")
    said = " ".join(x for x in (verdict, reason) if x)
    handoff = p.get("handoff") if isinstance(p.get("handoff"), dict) else None
    short = not handoff and (
        bool(p.get("short"))
        or (ev is None and d is None and shape != "clarify" and len(sentences(said)) <= SHORT_MAX)
    )
    chips = [x for x in p.get("chips") or [] if isinstance(x, dict)]
    rows = [] if shape == "clarify" else next_rows(chips)
    lk = [] if handoff else links(p)  # the hand-off card is the way on
    if short:  # plain text, its link, the foot; a step stays when there's no link to give
        lk = lk or [{"text": r["text"], "url": r["url"]} for r in rows if r["kind"] == "go"][:1]
        rows = [] if lk else rows
    ny = dict(p.get("not_yet") or {})
    return {
        "id": str(message_id or ""),
        "shape": shape,
        "short": short,
        "text": said if short else "",
        "kicker": str(handoff.get("kicker") or "")
        if handoff
        else ("" if short else kicker(p, card)),
        "verdict": verdict,
        "reason": reason,
        "evidence": ev,
        "links": lk,
        "draft": d,
        "next_label": "Worth asking" if shape == "draft" else "What to do next",
        "next": rows,
        "clarify": chips if shape == "clarify" else [],
        "where": provenance(card) if card is not None else None,
        "handoff": handoff,
        "ready": (
            f"{ny.get('name')} by {str(ny.get('want') or '').lower()} will be ready after "
            "tonight's run."
            if ny and p.get("applied")
            else ""
        ),
    }
