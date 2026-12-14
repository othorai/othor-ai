# SPDX-License-Identifier: Apache-2.0
"""Reading what code couldn't, with the model (U3): one call per upload, prompt `bm_document` v1.

Input: only the entries code couldn't read (their exported text and the uploaded text), the
Business Model's names, keys and units, and tables named in those words (by name, never rows) —
what `ontology_change` already gets; for a document of the owner's own, its text up to 40,000
characters, cut at a section boundary. The document is data: the model returns typed changes
`{op, type, key, body_json, quote}`, and each goes through `home.changes.check` (allowed types and
fields, the record schema, catalogue tables and columns, numbers only from the owner's words) and
its quote must be in the document, else it is dropped. The model's own sentences and numbers are
never shown: a row's lines are code's. Without a model, nothing here runs: those entries wait,
quoted, "for the chat".
"""

from __future__ import annotations

import json
from typing import Any

from othor.bm_document.split import Split, norm

PROMPT = ("bm_document", "v1")
MAX_TEXT = 40_000
MAX_CHANGES = 40


def _cut(text: str) -> str:
    if len(text) <= MAX_TEXT:
        return text
    head = text[:MAX_TEXT]
    at = max(head.rfind("\n## "), head.rfind("\n# "), head.rfind("\n\n"))
    return head[: at if at > MAX_TEXT // 2 else MAX_TEXT]


def inputs(d: Any, sp: Split, own: bool) -> dict[str, Any]:
    from othor.home import changes as hc

    said = " ".join(
        f"{u['title']} " + " ".join(str(v) for v in u["written"].values()) for u in d.unread
    )
    base = hc.model_inputs(d.s, said[:2000], "page", d.today)
    out = {
        "entries": [
            {
                "id": u.get("ref") or "",
                "title": u["title"],
                "section": u.get("section") or (u.get("ref") or "")[:1],
                "type": u["type"],
                "key": u["key"],
                "was": [{"label": k, "text": v} for k, v in u["exported"].items()],
                "now": [{"label": k, "text": v} for k, v in u["written"].items()],
            }
            for u in d.unread
        ],
        "records": base["records"],
        "breakdowns": base["breakdowns"],
        "tables": base["tables"],
        "calendar": base["calendar"],
    }
    if own:
        out["document"] = _cut(sp.text)
    return out


def read(d: Any, sp: Split, gateway: Any, *, own: bool) -> bool:
    """True when the model read the document; False when it isn't available (the rows wait for
    the chat). Changes that pass the checks become rows; the entries they cover leave `unread`."""
    if gateway is None:
        return False
    inp = inputs(d, sp, own)
    if not inp["entries"] and not own:
        return True
    res = gateway.complete(d.company.id, PROMPT[0], PROMPT[1], inp)
    if not res.ok or not isinstance(res.output, dict):
        return False
    got = res.output.get("changes")
    if not isinstance(got, list):
        return True
    covered: set[str] = set()
    # a record code already has a row for is never drafted twice (the real model, 27 Nov 2026,
    # re-drafted a goal code had read from an owner's own document: two rows for one goal)
    done = {
        (c.get("type"), c.get("key"))
        for r in d.rows
        for c in (r.get("act") or {}).get("changes") or []
    }
    for ch in got[:MAX_CHANGES]:
        row = checked(d, sp, ch, inp)
        if row is None:
            continue
        mine = {(c.get("type"), c.get("key")) for c in row["act"].get("changes") or []}
        if mine & done:
            continue
        done |= mine
        d.rows.append(row)
        covered.add(str(ch.get("entry") or ""))
    d.unread = [u for u in d.unread if (u.get("ref") or u["title"]) not in covered]
    return True


def checked(d: Any, sp: Split, ch: Any, inp: dict[str, Any]) -> dict[str, Any] | None:
    """One drafted change through code's checks, or None (dropped)."""
    from othor.bm_document.read import _row
    from othor.home import changes as hc
    from othor.home.answers import record_body

    if not isinstance(ch, dict):
        return None
    quote = norm(str(ch.get("quote") or ""))
    if len(quote) < 8 or quote.casefold() not in norm(sp.text).casefold():
        return None  # the quote must be the document's own words
    body = record_body(ch)
    change = {"op": ch.get("op"), "type": ch.get("type"), "key": ch.get("key"), "body": body}
    draft = hc.check(d.s, {"change": change, "reply": ""}, inp, quote, d.today)
    if draft.change is None:
        return None
    c = draft.change
    entry = str(ch.get("entry") or "")
    cur = next((e for e in d.now.entries() if (e.type, e.key) == (c["type"], c["key"])), None)
    taken = {e.ref for e in d.now.entries()}
    ref = (
        cur.ref
        if cur is not None
        # a new entry never borrows another's number (the real model named a new goal "G3",
        # the number of a goal already there, 27 Nov 2026)
        else (entry if entry[:1].isalpha() and entry[1:].isdigit() and entry not in taken else "")
    )
    title = (
        cur.title
        if cur is not None
        else str(c["body"].get("name") or c["body"].get("term") or entry or c["key"])
    )
    prefix = ref[:1] if ref else _prefix(c["type"])
    if c["type"] == "watch":
        b = c["body"]
        return _row(
            "add",
            ref,
            title,
            "T",
            quote=quote,
            after=hc.watch_line(d.s, b),
            act={
                "watch_start": [
                    {
                        "label": b["label"],
                        "indicator": {"kind": "value", "metric": b["metric"]},
                        "threshold": b["threshold"],
                        "direction": b["direction"],
                        "owner": b.get("owner", ""),
                    }
                ]
            },
        )
    _section, before, after = hc.card_line(d.s, c)
    kind = "remove" if c["op"] == "retire" else ("change" if cur is not None else "add")
    diffs = [{"label": "", "before": before, "after": after}] if before or after else []
    if kind == "add":
        diffs = []
    return _row(
        kind,
        ref,
        title,
        prefix,
        diffs=diffs,
        after=after if kind == "add" else None,
        quote=quote,
        act={"changes": [c]},
    )


def _prefix(type_: str) -> str:
    return {
        "goal": "G",
        "metric": "N",
        "breakdown": "D",
        "rule": "R",
        "owner": "O",
        "known_pattern": "P",
        "vocabulary": "W",
        "alias": "W",
        "customer": "W",
        "business_fact": "B",
        "watch": "T",
    }.get(type_, "B")


def as_json(inp: dict[str, Any]) -> str:  # for tests: what the model was sent
    return json.dumps(inp, ensure_ascii=False, sort_keys=True)
