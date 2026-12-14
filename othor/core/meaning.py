# SPDX-License-Identifier: Apache-2.0
"""Words that carry meaning (0.48 F3, owner 4 Dec 2026): a status (off track, at risk, on course,
good news), a direction (rose, fell, stepped up) or where a number sits (within its usual range,
above the goal). Code computes them, as it computes figures; a model may write the sentence
around them but never change, drop or add one.

- `words(text)`: the meaning words a text says, in lower case;
- `status(text)`: only the status words (what a figure beside them is said to be doing);
- `grounded(output, given)`: every status word the output says was in what it was given (a
  direction is checked against the computed signs: `othor.ai.guards.contradiction`).

The guards that use these: `othor.ai.slots` (a model's sentence with slots), `othor.ai.guards`
(`meaning_grounded`) and the figure check of every written report (`othor.briefs.figures`).
"""

from __future__ import annotations

import re

STATUS = (
    r"off track",
    r"at risk",
    r"on course",
    r"on track",
    r"good news",
    r"within (?:its|the|their) usual range",
    r"(?:above|below) (?:its|the|their) usual range",
    r"(?:above|below) (?:the|its|their) goal",
)
DIRECTION = (
    r"rose",
    r"fell",
    r"stepped (?:up|down)",
    r"went (?:up|down)",
    r"increased",
    r"decreased",
    r"grew",
    r"dropped",
    r"declined",
    r"doubled",
    r"tripled",
    r"halved",
)
# #318 (owner, 6 Dec 2026): other ways of writing a status, each read as its preset word, so a
# model can't slip a status past the check by saying it differently ("on schedule" for "on
# track", "lagging" for "off track"). A pattern that maps to "" is consumed and says no status
# ("outside the normal range" is not "within the normal range"). At one place in a text the first
# pattern that matches wins, so the longer readings come first.
VARIANTS: tuple[tuple[str, str], ...] = (
    (r"(?:outside|beyond) (?:the |its |their )?normal range", ""),
    (r"above (?:the |its |their )?normal range", "above its usual range"),
    (r"below (?:the |its |their )?normal range", "below its usual range"),
    (r"in line with (?:the |its |their )?(?:normal|usual)(?: range)?", "within its usual range"),
    (r"(?:within )?(?:the |its |their )?normal range", "within its usual range"),
    (r"on (?:target|plan|schedule)", "on track"),
    # beating a goal is on track whichever way the goal points (owner, 6 Dec 2026): "dispatch
    # time beat the goal" is right for an at-most goal the facts call "below the goal"
    (r"ahead of (?:the |its |their )?(?:plan|target|schedule)", "on track"),
    (r"beat (?:the|its|their) (?:goal|target)", "on track"),
    (r"above (?:the |its |their )?target", "on track"),
    (r"below (?:the |its |their )?target", "below its goal"),
    (r"off (?:target|plan)", "off track"),
    (r"behind (?:the |its |their )?(?:plan|target|schedule)", "off track"),
    (r"lagging(?! indicators?)", "off track"),
    (r"slipping", "off track"),
    (r"falling short", "off track"),
    (r"missed (?:the|its|their) (?:goal|target)", "off track"),
    (r"in danger", "at risk"),
)
# the preset patterns read as themselves (None), then the variants
_TABLE: tuple[tuple[str, str | None], ...] = tuple((p, None) for p in STATUS) + VARIANTS
_STATUS = re.compile(
    r"\b(?:" + "|".join(f"(?P<s{i}>{p})" for i, (p, _w) in enumerate(_TABLE)) + r")\b",
    re.IGNORECASE,
)
_DIRECTION = re.compile(r"\b(?:" + "|".join(DIRECTION) + r")\b", re.IGNORECASE)


def _norm(w: str) -> str:
    return " ".join(w.lower().split()).replace(" their ", " its ").replace(" the ", " its ")


def _said(m: re.Match[str]) -> str:
    """A status match as its preset word ("on schedule" → "on track"); "" for none."""
    preset = _TABLE[int(str(m.lastgroup)[1:])][1]
    return _norm(m.group(0)) if preset is None else preset


def words(text: str) -> set[str]:
    """The meaning words a text says (lower case; "the usual range" and "its usual range" are
    one; a status said another way is its preset word, #318)."""
    t = text or ""
    got = {w for m in _STATUS.finditer(t) if (w := _said(m))}
    return got | {_norm(m.group(0)) for m in _DIRECTION.finditer(t)}


_AMOUNT_BEFORE = re.compile(
    r"(?:\d|\b(?:Cr|L|K|M|B|lakh|crore|money|puts?|putting|placed?|places))\s*$", re.IGNORECASE
)


def status(text: str) -> set[str]:
    """The status words a text says, each as its preset word; "at risk" after an amount ("₹1.4
    Cr at risk") or a verb ("what it puts at risk") is what is at stake, not a status."""
    t = text or ""
    out = set()
    for m in _STATUS.finditer(t):
        if m.group(0).lower() == "at risk" and _AMOUNT_BEFORE.search(t[: m.start()]):
            continue
        if w := _said(m):
            out.add(w)
    return out


def grounded(output: str, given: str) -> bool:
    """Every status word in the output is one the computed input says. A direction is checked
    against the computed signs instead (`othor.ai.guards.contradiction`): "fell" for an input's
    "down ₹1.4 Cr" is the same direction in other words, never a new one."""
    return status(output) <= status(given)
