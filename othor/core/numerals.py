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


# 0.61.17: a figure said as a multiple, a part or a vague amount. Kept apart from `numerals`, which
# the Business Model's catalogue and the file readers use for plain numbers. Words of time ("the
# second half", "this quarter") and of order ("the third week") are not figures.
_N = r"(?<!first )(?<!second )(?<!other )(?<!latter )(?<!last )(?<!next )(?<!this )"
_SAID = [
    (r"\bdoubl(?:ed|es|ing)\b(?!-)|\btwice (?:as|the|its|their|what)\b|\btwofold\b", "×2"),
    (r"\btripl(?:ed|es|ing)\b|\bthrice (?:as|the|its|their|what)\b", "×3"),
    (r"\bquadrupl(?:ed|es|ing)\b", "×4"),
    (
        r"\bhalv(?:ed|es|ing)\b|\bby (?:a )?half\b|\bin half\b"
        rf"|{_N}\bhalf (?:of|the|its|their|as)\b|½",
        "1/2",
    ),
    (r"\ba third of\b|\bby a third\b|\bone[- ]third\b|⅓", "1/3"),
    (r"\btwo[- ]thirds\b|⅔", "2/3"),
    (r"\ba quarter of (?!the (?:\w+ )?year\b)|\bby a quarter\b|\bone[- ]quarter of\b|¼", "1/4"),
    (r"\bthree[- ]quarters\b|¾", "3/4"),
    (r"\b(?:a|by a|one)[- ]fifth(?: of)?\b", "1/5"),
    (r"\b(?:a|by a|one)[- ]tenth(?: of)?\b", "1/10"),
    (r"\ba dozen\b", "12"),
]
_MULTIPLES = [(re.compile(rx, re.IGNORECASE), token) for rx, token in _SAID]
_FOLD = re.compile(
    r"\b(three|four|five|six|seven|eight|nine|ten|twenty|hundred)[- ]?fold\b", re.IGNORECASE
)
_VAGUE = re.compile(
    r"\b(?:several|few|many|some)\s+(hundred|thousand|lakh|crore|million|billion)s?\b"
    r"|(?<!\d )(?<!\d)(?<!in )\b(ten|dozen|hundred|thousand|lakh|crore|million|billion)s\b",
    re.IGNORECASE,
)


def multiples(text: str) -> set[str]:
    """The figures a text says without a number: "doubled", "by a third", "several crore"."""
    out = {token for rx, token in _MULTIPLES if rx.search(text)}
    for m in _FOLD.finditer(text):
        w = m.group(1).lower()
        out.add(f"×{_SMALL.get(w) or _TENS.get(w) or _MULT[w]}")
    for m in _VAGUE.finditer(text):
        if m.group(1) or not _WORD_BEFORE.search(text[: m.start()]):
            out.add(f"some {(m.group(1) or m.group(2)).lower()}")
    return out


_WORD_BEFORE = re.compile(r"\b(?:" + "|".join([*_SMALL, *_TENS, *_MULT]) + r")[- ]$", re.IGNORECASE)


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
# A scale written right after a figure: a spaced word ("₹9.8 L", "₹60 Cr", "5 million"), a spaced
# capital K, M or B, or glued to it: the USD form "$58K" / "$1.2M", and "₹2Cr" / "₹2L" as a model
# may write them. Spaced lowercase "m" is metres ("12 m"). A scale written as a word reads in any
# case ("₹2 Crore", "₹2 Lakh", "5 Million", "₹2 LAKH"): only the one-letter forms keep their case.
_WORDS = r"(?i:lakhs?|crores?|lacs?|millions?|billions?|thousand)"
_SCALE = (
    r"(?:"
    rf"\s+(?P<word>{_WORDS}|[Cc][Rr]|[Ll])\b"
    r"|(?P<glued>[KMBkmb]|[Cc]r|L|(?i:lakhs?|crores?))\b"
    r"|\s+(?P<big>[KMB])\b"
    r")"
)
_DIGIT_UNIT = re.compile(
    r"(?<![\w{])(?P<coef>[+\-−]?\s?[₹$]?\s?[+\-−]?\d[\d,]*(?:\.\d+)?)" + _SCALE
)
_SCALE_AT = re.compile(_SCALE)
_FOLLOWING_UNIT = re.compile(rf"\s+({_WORDS}|[Cc][Rr]|[Ll]|[KMB])\b")


def _canon_unit(token: str) -> str | None:
    return _CANON.get(token.lower())


def _unit_of(m: re.Match[str]) -> str | None:
    return _canon_unit(m.group("word") or m.group("glued") or m.group("big") or "")


def scale_at(text: str, pos: int) -> str | None:
    """The scale written right after `pos` ("lakh", "crore", "thousand", "million", "billion"),
    or None: what follows a slot, "{n1} crore" or "{n1}M"."""
    m = _SCALE_AT.match(text, pos)
    return _unit_of(m) if m else None


def scale_of(figure: str) -> str | None:
    """The scale a figure carries itself: "₹2 L" → "lakh", "$1.2M" → "million", "5" → None."""
    found = _digit_units(figure)
    return found[0][1] if found else None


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
        unit = _unit_of(m)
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
