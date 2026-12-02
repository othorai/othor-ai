# SPDX-License-Identifier: Apache-2.0
"""The numbers in a text, numerals and numbers written as words (#118). Plain text only, no
model: the guards (`othor.ai.guards`) and the Ontology's catalogue check both read it, and the
Ontology may not import the AI module (pyproject import contracts)."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_NUM = re.compile(r"\d+(?:[.,]\d+)*")

_SMALL = {
    w: i
    for i, w in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        ]
    )
}
_TENS = {
    w: 10 * i
    for i, w in enumerate(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"], 2
    )
}
_MULT = {"hundred": 100, "thousand": 1000}
_UNITS = {"lakh", "lakhs", "crore", "crores", "million", "millions", "billion", "billions"}
_WORD = re.compile(
    r"\b(?:"
    + "|".join([*_SMALL, *_TENS, *_MULT, *_UNITS])
    + r")(?:[- ](?:"
    + "|".join([*_SMALL, *_TENS, *_MULT, *_UNITS, "and"])
    + r"))*\b",
    re.IGNORECASE,
)


def _word_numbers(text: str) -> set[str]:
    """Numbers written as words (#118): "Fourteen customers" → 14, "twenty-one" → 21, "three
    hundred" → 300, "two lakh" → 2 (the unit is a unit, as "2 L" in the input). A lone "one" or
    "zero" is left alone ("one question", "zero in on"), and "one" leading a compound counts."""
    return {n for n, _unit, _end in _word_spans(text)}


def _word_spans(text: str) -> list[tuple[str, str | None, int]]:
    """Each word-number as (coefficient, scale or None, end). "two lakh" is ("2", "lakh"): the
    coefficient is what `numerals` keeps, and the scale is checked separately."""
    out: list[tuple[str, str | None, int]] = []
    for m in _WORD.finditer(text):
        words = [w for w in re.split(r"[- ]", m.group(0).lower()) if w and w != "and"]
        if words in (["one"], ["zero"]):
            continue
        total, cur, seen = 0, 0, False
        unit: str | None = None
        for w in words:
            if w in _SMALL:
                cur += _SMALL[w]
                seen = True
            elif w in _TENS:
                cur += _TENS[w]
                seen = True
            elif w in _MULT:
                cur = (cur or 1) * _MULT[w]
                if w == "thousand":
                    total, cur = total + cur, 0
                seen = True
            else:  # a unit word ends the number
                unit = _canon_unit(w)
                break
        if seen:
            out.append((str(total + cur), unit, m.end()))
    return out


def numerals(text: str) -> set[str]:
    """Every number in the text: numerals, and numbers written as words (#118)."""
    return {m.group(0).replace(",", "") for m in _NUM.finditer(text)} | _word_numbers(text)


# Scales a model can attach to a figure. "thousand" is already applied inside a word-number
# ("three thousand" is 3000). Spaced lowercase "m" is metres ("12 m"), so it is not a scale;
# the money formatter writes millions as "M" or "million".
_UNIT_SCALE = {
    "lakh": Decimal(100_000),
    "crore": Decimal(10_000_000),
    "thousand": Decimal(1_000),
    "million": Decimal(1_000_000),
    "billion": Decimal(1_000_000_000),
}
_CANON = {
    "l": "lakh",
    "lakh": "lakh",
    "lakhs": "lakh",
    "lac": "lakh",
    "lacs": "lakh",
    "cr": "crore",
    "crore": "crore",
    "crores": "crore",
    "k": "thousand",
    "thousand": "thousand",
    "m": "million",
    "million": "million",
    "millions": "million",
    "b": "billion",
    "billion": "billion",
    "billions": "billion",
}
# "₹9.8 L", "₹60 Cr", "5 million", and the glued USD form "$58K" / "$1.2M".
_DIGIT_UNIT = re.compile(
    r"(?<![\w{])"
    r"(?P<coef>[+\-−]?\s?[₹$]?\s?[+\-−]?\d[\d,]*(?:\.\d+)?)"
    r"(?:"
    r"\s+(?P<word>lakhs?|crores?|lacs?|millions?|billions?|thousand|[Cc][Rr]|[Ll])\b"
    r"|(?P<glued>[KMBkmb])\b"
    r"|\s+(?P<big>[KMB])\b"
    r")"
)
_FOLLOWING_UNIT = re.compile(
    r"\s+(lakhs?|crores?|lacs?|millions?|billions?|thousand|[Cc][Rr]|[Ll]|[KMB])\b"
)


def _canon_unit(token: str) -> str | None:
    return _CANON.get(token.lower())


def _coef(raw: str) -> str | None:
    m = _NUM.search(raw)
    return m.group(0).replace(",", "") if m else None


def _clashes(text: str, end: int, unit: str) -> bool:
    """A second, different scale follows ("2 L crore"). The same scale twice does not."""
    nxt = _FOLLOWING_UNIT.match(text, end)
    other = _canon_unit(nxt.group(1)) if nxt else None
    return other is not None and other != unit


def _digit_units(text: str) -> list[tuple[str, str, int]]:
    out: list[tuple[str, str, int]] = []
    for m in _DIGIT_UNIT.finditer(text):
        coef = _coef(m.group("coef"))
        unit = _canon_unit(m.group("word") or m.group("glued") or m.group("big") or "")
        if coef and unit:
            out.append((coef, unit, m.end()))
    return out


def _scaled(coef: str, unit: str) -> str | None:
    try:
        n = Decimal(coef) * _UNIT_SCALE[unit]
    except InvalidOperation:
        return None
    s = format(n, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _amounts(text: str) -> list[tuple[str, str, bool]]:
    found = [(c, u, _clashes(text, end, u)) for c, u, end in _digit_units(text)]
    found += [(c, u, _clashes(text, end, u)) for c, u, end in _word_spans(text) if u]
    return found


def coefficients_from_scale(output: str, allowed: set[str]) -> set[str]:
    """Coefficients whose scaled amount `allowed` already holds: "2" from "2 lakh" when
    200000 is allowed. A clashing second scale explains nothing."""
    out: set[str] = set()
    for coef, unit, clash in _amounts(output):
        if clash:
            continue
        scaled = _scaled(coef, unit)
        if scaled is not None and scaled in allowed:
            out.add(coef)
    return out


def units_grounded(output: str, source: str) -> bool:
    """Every scale a number wears in `output` is that number's scale in `source`, or `source`
    holds the scaled amount ("2 lakh" and 200000). "2 L" does not ground "2 crore", and "5"
    does not ground "5 million"."""
    asked = _amounts(output)
    if any(clash for _c, _u, clash in asked):
        return False
    if not asked:
        return True
    have = {(c, u) for c, u, _clash in _amounts(source)}
    bare = numerals(source)
    for coef, unit, _clash in asked:
        scaled = _scaled(coef, unit)
        if (coef, unit) not in have and (scaled is None or scaled not in bare):
            return False
    return True
