# SPDX-License-Identifier: Apache-2.0
"""Answers stored before 0.43.2, shown as they read now (the 19 Nov "update on numbers"
conversation): a fact whose value was stored as a dict's text ("{'kind': 'history', 'text': '1
months of history'}", from the number tool of 0.26) reads as its text, "1 months" reads "1
month", and the cards a stored answer shows follow today's rule (`turn.shown_cards`: no card
that only says it has nothing beside one with figures, no card with a title alone). Nothing is
recomputed: the stored figures are shown as stored."""

from __future__ import annotations

import ast
import re
from typing import Any

ONE = re.compile(r"\b1 (day|week|month|year|night)s\b")


def clean_value(v: Any) -> str:
    """A stored fact's value as words: a dict's text, a plural fixed after 1."""
    s = str(v if v is not None else "")
    if s.startswith("{") and s.endswith("}"):
        try:
            d = ast.literal_eval(s)
        except (ValueError, SyntaxError):
            d = None
        if isinstance(d, dict):
            s = str(d.get("text") or "")
    return ONE.sub(r"1 \1", s)


def clean_card(c: dict[str, Any]) -> dict[str, Any]:
    """A stored card with its facts and lines as words (see `clean_value`)."""
    out = dict(c)
    out["facts"] = [[str(k), clean_value(v)] for k, v in c.get("facts") or [] if clean_value(v)]
    out["lines"] = [clean_value(x) for x in c.get("lines") or [] if clean_value(x)]
    return out


def shown(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The stored cards of one answer (or of a conversation's answers together) to show."""
    from othor.chat.turn import shown_cards

    return shown_cards([clean_card(c) for c in cards if isinstance(c, dict)])
