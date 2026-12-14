# SPDX-License-Identifier: Apache-2.0
"""Whole replies (Chat 2.0, M43.2; #208: a reply cut mid-word, "from the invoi").

Model text in the chat is never sliced by characters. Its length is set in the prompt; a reply
that still runs long is cut by code at its last full sentence (`whole`), so what the owner reads
always ends where a sentence ends. A guard test (`tests/guards/test_whole_replies.py`) fails on a
`[:N]` applied to model output in `othor/chat` and `othor/home/changes.py`.

Also here: sentences a draft reply may never say before Apply ("is now", "done", "I've saved"),
and the "ask your admin" line an admin is never told (0.43, section 6a)."""

from __future__ import annotations

import re
from typing import Any

SENTENCE_END = re.compile(r"[.!?…](?:[\"'”’)\]]*)(?=\s|$)")
# a reply to a draft never claims it happened (only the Applied line does, after Apply)
CLAIMS = re.compile(
    r"\b(is now|are now|now (?:counts?|reads?|uses?|is|are)|done\b|I(?:'|’)ve (?:saved|set|"
    r"added|changed|updated|recorded|applied)|(?:has|have) been (?:saved|set|added|changed|"
    r"updated|recorded|applied)|it(?:'|’)s (?:saved|set|done))",
    re.I,
)
ASK_ADMIN = re.compile(r"\b(ask|contact|check with) (your|an|the) (othor (ai )?)?admin", re.I)


def sentences(text: str) -> list[str]:
    """The text's sentences, each with its end mark; a last part without one is kept as is."""
    out, start = [], 0
    for m in SENTENCE_END.finditer(text):
        part = text[start : m.end()].strip()
        if part:
            out.append(part)
        start = m.end()
    rest = text[start:].strip()
    if rest:
        out.append(rest)
    return out


def whole(text: str, limit: int) -> str:
    """The text (its paragraphs kept), or when longer than `limit` characters, its full
    sentences up to the limit. With no sentence end inside the limit, the words up to it and an
    ellipsis (never a word cut in half)."""
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    cut = 0
    for m in SENTENCE_END.finditer(text):
        if m.end() > limit:
            break
        cut = m.end()
    if cut:
        return text[:cut].rstrip()
    words = text[: limit + 1].rsplit(None, 1)[0].rstrip(",;:—- ")
    return words + "…"


def drop_claims(text: str) -> str:
    """A draft's reply without the sentences that say it already happened."""
    return " ".join(s for s in sentences(text) if not CLAIMS.search(s))


def drop_ask_admin(text: str, *, admin: bool) -> str:
    """An admin is never told to ask an admin (they can apply it themselves)."""
    if not admin:
        return text
    return " ".join(s for s in sentences(text) if not ASK_ADMIN.search(s))


def who_can_apply(role: str) -> str:
    """The line for someone who can't apply a draft: who can, and that the draft waits."""
    if role == "admin":
        return ""
    return "An admin of your company can apply this; the draft stays here for them."


def draft_lead(items: list[dict[str, Any]]) -> str:
    """The sentence above a draft, built by code from the draft itself (0.43, section 6a: a
    model's "each month" once sat above a yearly card). Never says it happened: only the
    Applied line does, after Apply."""
    if not items:
        return ""
    if len(items) > 1:
        return f"Here are the {len(items)} changes I'd make."
    it = items[0]
    before, after = str(it.get("before") or ""), str(it.get("after") or "")
    verb = str(it.get("text") or "").split(" · ", 1)[0]
    if verb == "Remove" or (before and not after):
        return f"I'd remove this: {_ended(before)}"
    if before and after and before != after:
        return f"I'd change {_bare(before)} to {_ended(after)}"
    if before:
        return f"Here is the change to {_ended(before)}"
    return f"I'd add this: {_ended(after)}"


def _bare(line: str) -> str:
    """A line inside a sentence: without its own full stop."""
    return line.rstrip().removesuffix(".")


def _ended(line: str) -> str:
    """A line that ends the sentence: one end mark, never two (0.43.1, eval 22: the owner's line
    "New customers moves with net revenue." read "…revenue.." in the lead)."""
    line = line.rstrip()
    return line if line.endswith((".", "!", "?", "…")) else line + "."
