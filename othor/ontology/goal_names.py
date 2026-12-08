# SPDX-License-Identifier: Apache-2.0
"""A goal's name that carries its target (#178, owner 27 Nov 2026): a goal is named in words
("DSO under 45 days"), drafted at setup or typed by the owner. When its target changes, code finds
the old target written in the name, the way the number's unit writes it (45 days, ₹60 Cr, 40%), and
writes the new one in its place, in the same form: "DSO under 42 days". No model; a name with no
such figure, or more than one, is left as it is."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from othor.core.numbers import N

# a figure in a name: an optional currency sign, the number, an optional unit word right after it
_FIGURE = re.compile(
    r"(?<![A-Za-z0-9.,])(?P<cur>[₹$]\s?)?(?P<num>\d[\d,]*(?:\.\d+)?)"
    r"(?P<tail>\s?(?:%|percent\b|crores?\b|cr\b|lakhs?\b|lacs?\b|l\b|k\b|mn\b|million\b|bn\b|"
    r"billion\b|b\b|m\b|days?\b|d\b|hours?\b|hrs?\b|h\b))?"
    r"(?![A-Za-z0-9])",
    re.I,
)


def _read(unit: str | None, cur: str, num: str, tail: str) -> Decimal | None:
    """The figure in the goal's stored unit (a percent as a share), or None."""
    from othor.briefs import values

    t = tail.strip().lower()
    if t == "percent":
        t = "%"
    if t in ("day", "days"):
        t = "days"
    if t in ("hour", "hours", "hr", "hrs"):
        t = "h"
    if unit in ("percent", "ratio") and t not in ("", "%"):
        return None
    if unit in ("days",) and t not in ("", "d", "days"):
        return None
    if unit == "hours" and t not in ("", "h"):
        return None
    if unit in ("count", None, "") and t not in ("",):
        return None
    text = f"{cur.strip()}{num}" + (f" {t}" if t and t != "%" else t)
    try:
        return values.parse(unit, text)
    except (ValueError, InvalidOperation):
        return None


def _write(n: Decimal, like: str) -> str:
    """`n` written like the old figure: grouped when it was, its decimals when it had them,
    otherwise to the decimals `n` needs (two at most)."""
    places = len(like.split(".", 1)[1]) if "." in like else 0
    n = n.normalize()
    exp = n.as_tuple().exponent
    need = min(2, max(0, -exp)) if isinstance(exp, int) else 0
    d = max(places, need)
    if "," in like:
        return N.show(N.number(n), decimals=d)
    return f"{n:.{d}f}"


def renamed(name: str, unit: str | None, old: Any, new: Any) -> str | None:
    """The name with its old target swapped for the new one, or None when the name doesn't
    carry the old target exactly once (or the target didn't change)."""
    try:
        o, n = Decimal(str(old)), Decimal(str(new))
    except (InvalidOperation, ValueError):
        return None
    if not name or o == n or o == 0:
        return None
    hits = []
    for m in _FIGURE.finditer(name):
        v = _read(unit, m.group("cur") or "", m.group("num"), m.group("tail") or "")
        if v is not None and v == o:
            hits.append(m)
    if len(hits) != 1:
        return None
    m = hits[0]
    num = m.group("num")
    shown = Decimal(num.replace(",", ""))
    scale = o / shown  # the unit word's scale: 1 for days, 1e7 for Cr, 0.01 for a percent
    written = _write(n / scale, num)
    return name[: m.start("num")] + written + name[m.end("num") :]


def name_line(before: str, after: str) -> str:
    """The second line of a change: 'Name: DSO under 45 days → DSO under 42 days'."""
    return f"Name: {before} → {after}"
