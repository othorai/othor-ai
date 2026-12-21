# SPDX-License-Identifier: Apache-2.0
"""Words match their figures (the demo review, owner 21 Dec 2026): a magnitude or direction word
("doubled", "tripled", "halved", "rose", "fell", "up from", "stepped up", "widened") must agree
with the figures the same item shows. On the frozen demo's 1 Nov night "Dispatch time spread at
Coimbatore tripled" stood over "The slowest tenth now take 4.9 days, up from 4.6 days": every
figure came from the finding (non-negotiable 1 held), yet the word said something the figures
didn't. Only pairs a sentence actually shows are judged; a word with no pair is left alone.

`problems(texts)` takes one item's visible texts (title, line, …) and returns what disagrees."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import NamedTuple

MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
SCALE = {
    "cr": Decimal(10_000_000),
    "l": Decimal(100_000),
    "m": Decimal(1_000_000),
    "k": Decimal(1000),
}
# a figure: sign, currency, number, then a scale or unit word; never a date ("7 Sep")
FIG = re.compile(
    r"(?P<sign>[−+-])?(?P<cur>[₹$])?(?P<num>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s?(?P<scale>Cr|L|M|K|k)\b)?"
    r"(?P<unit>\s?%|\s?(?:days?|d|hours?|h|weeks?|months?|m|metres|points?)\b)?"
    rf"(?!\s{MONTHS}\b)(?![\d/])"
)
PAIR = re.compile(
    r"(?:\bfrom\s+)?(?P<a>{f})\s+(?:to|→)\s+(?P<b>{f})".format(
        f=r"[−+-]?[₹$]?\d[\d,.]*(?:\s?(?:Cr|L|M|K|k)\b)?(?:\s?%|\s?(?:days?|d|hours?|h|metres|points?)\b)?"
    )
)
UP_FROM = re.compile(
    r"(?P<b>[−+-]?[₹$]?\d[\d,.]*(?:\s?(?:Cr|L|M|K|k)\b)?(?:\s?%|\s?(?:days?|d|hours?|h|metres|points?)\b)?)"
    r",?\s+(?P<way>up|down)\s+from\s+"
    r"(?P<a>[−+-]?[₹$]?\d[\d,.]*(?:\s?(?:Cr|L|M|K|k)\b)?(?:\s?%|\s?(?:days?|d|hours?|h|metres|points?)\b)?)"
    rf"(?!\s{MONTHS}\b)"
)
UP = r"\b(?:rose|grew|grown|climbed|jumped|stepped up|increased|went up)\b"
DOWN = r"\b(?:fell|shrank|dropped|stepped down|decreased|went down|declined)\b"
MAGNITUDE = {
    "doubled": (Decimal("1.75"), Decimal("2.75")),
    "tripled": (Decimal("2.75"), Decimal("3.75")),
    "quadrupled": (Decimal("3.75"), Decimal("4.75")),
    "halved": (Decimal("0.4"), Decimal("0.6")),
}


class Pair(NamedTuple):
    a: Decimal
    b: Decimal
    text: str


def value(s: str) -> Decimal | None:
    m = FIG.search(s.strip())
    if not m:
        return None
    v = Decimal(m["num"].replace(",", "").rstrip("."))
    if m["scale"]:
        v *= SCALE[m["scale"].lower()]
    if m["sign"] in ("−", "-"):
        v = -v
    return v


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;])\s+(?=[A-Z₹$])", text) if s.strip()]


def pairs(sentence: str) -> list[Pair]:
    out = []
    for m in PAIR.finditer(sentence):
        if re.match(rf"\s{MONTHS}\b", sentence[m.end("a") :]) or re.match(
            rf"\s{MONTHS}\b", sentence[m.end("b") :]
        ):
            continue  # a date range ("from 7 Sep to 14 Sep")
        a, b = value(m["a"]), value(m["b"])
        if a is not None and b is not None:
            out.append(Pair(a, b, m.group(0)))
    for m in UP_FROM.finditer(sentence):
        a, b = value(m["a"]), value(m["b"])
        if a is not None and b is not None:
            out.append(Pair(a, b, m.group(0)))
    return out


def _ratio(sentence: str, ps: list[Pair]) -> tuple[Decimal, str] | None:
    """How many times larger the item's figures say it got: a range now against a range before
    ("A to B, against C to D before") by their widths, else the first pair's ends."""
    if len(ps) >= 2 and re.search(r"\bagainst\b", sentence) and re.search(r"\bbefore\b", sentence):
        now, was = ps[0], ps[1]
        w1, w0 = abs(now.b - now.a), abs(was.b - was.a)
        if w0:
            return w1 / w0, f"{now.text} against {was.text}"
    if ps and ps[0].a:
        return abs(ps[0].b) / abs(ps[0].a), ps[0].text
    return None


def _widths(sentence: str, ps: list[Pair]) -> tuple[Decimal, Decimal, str] | None:
    """A range now against a range before ("A to B, against C to D before"): both widths."""
    if len(ps) >= 2 and re.search(r"\bagainst\b", sentence) and re.search(r"\bbefore\b", sentence):
        now, was = ps[0], ps[1]
        return abs(now.b - now.a), abs(was.b - was.a), f"{now.text} against {was.text}"
    return None


def problems(texts: list[str]) -> list[str]:
    """What disagrees among one item's texts: a word against the figures shown with it."""
    out: list[str] = []
    sentences = [s for t in texts if t for s in _sentences(t)]
    shown = [(s, pairs(s)) for s in sentences]
    item_pairs = [(s, ps) for s, ps in shown if ps]
    for s, ps in shown:
        low = s.lower()
        for word, (lo, hi) in MAGNITUDE.items():
            if not re.search(rf"\b{word}\b", low):
                continue
            # the sentence's own figures, else the item's (a title's verb, its line's figures)
            src = (s, ps) if ps else (item_pairs[0] if item_pairs else None)
            if src is None:
                continue
            r = _ratio(*src)
            if r is not None and not (lo <= r[0] < hi):
                out.append(f'"{word}" in "{s}" but the figures shown ({r[1]}) are ×{r[0]:.2f}')
        # a spread "widened" / "narrowed": judged only against a range now and a range before
        for word, wider in (("widened", True), ("narrowed", False)):
            if not re.search(rf"\b{word}\b", low):
                continue
            ranges = [w for w in (_widths(x, xs) for x, xs in [(s, ps), *item_pairs]) if w]
            if ranges:
                w1, w0, said = ranges[0]
                if (w1 > w0) != wider or w1 == w0:
                    out.append(
                        f'"{word}" in "{s}" but the ranges shown ({said}) are {w1} against {w0}'
                    )
        if not ps and item_pairs:  # a title's direction word, its line's "from … to …"
            p = item_pairs[0][1][0]
            if p.a != p.b and re.search(r"\bto\b|→", p.text):
                if re.search(UP, low) and not re.search(DOWN, low) and p.b < p.a:
                    out.append(f'a rise word in "{s}" but the figures shown ({p.text}) fall')
                if re.search(DOWN, low) and not re.search(UP, low) and p.b > p.a:
                    out.append(f'a fall word in "{s}" but the figures shown ({p.text}) rise')
        for p in ps:
            if p.a == p.b:
                continue
            up = p.b > p.a
            said = p.text.lower()
            if re.search(r"\bup from\b", said) and not up:
                out.append(f'"up" in "{s}" but {p.text} is a fall')
            if re.search(r"\bdown from\b", said) and up:
                out.append(f'"down" in "{s}" but {p.text} is a rise')
            if "from" in said or "→" in said:
                if re.search(UP, low) and not re.search(DOWN, low) and not up:
                    out.append(f'a rise word in "{s}" but {p.text} is a fall')
                if re.search(DOWN, low) and not re.search(UP, low) and up:
                    out.append(f'a fall word in "{s}" but {p.text} is a rise')
    return out
