# SPDX-License-Identifier: Apache-2.0
"""Numbers as slots (#122, 0.37): the model writes {n1}, code writes the number (rule 1).

The numbers guard checks that every number a model writes appears somewhere in its input, so a
computed number under the wrong label passed ("3 were suppressed" when the card says Suppressed 2
and Could not run 3). With slots, each figure reaches the model as a labelled slot
({n1} = "Suppressed: 2"); the model writes the slot where the figure goes and code fills in the
value. A sentence with a digit or a number in words outside a slot, or a slot it wasn't given, is
dropped. The numbers guard still checks what is left, as a second line.

Same method as the fine-tune test of 25 Nov 2026 (finetune-lab/brief-wording, placeholders.py).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from othor.ai.guards import _word_numbers, multiples, numbers_grounded
from othor.core import meaning
from othor.core.numerals import scale_at, scale_of

SLOT = re.compile(r"\{n(\d+)\}")
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
# a number as text shows it, the longest kinds first: money, a day and month, a month and year,
# 2nd, a code with a digit (TiO2, FY27), then a plain number with its unit (12%, 4.3, 3 pp, 90+)
_SPAN = re.compile(
    "|".join(
        [
            r"[+\-−]?₹\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:Cr|L|K|k|lakh|crore)\b)?",
            rf"\b\d{{1,2}}\s{_MONTH}(?:\s\d{{4}})?",
            rf"\b{_MONTH}\s\d{{4}}\b",
            r"\b\d{4}-\d{2}-\d{2}\b",
            r"\b\d+(?:st|nd|rd|th)\b",
            r"(?<!{)\b[A-Za-z]+\d\w*",
            r"(?<![\w{])[+\-−]?\d[\d,]*(?:\.\d+)?(?:\s?%|\s?pp\b|×|x\b|\+)?",
        ]
    )
)
_DIGIT = re.compile(r"\d")
_PARTS = re.compile(r"((?<=[.!?])\s+)")
INSTRUCTION = (
    "Numbers, dates, percentages and amounts reach you only as slots: {n1}, {n2}, … Each slot "
    "says what it is. Write the slot itself where its figure belongs, exactly as given, and only "
    "for the thing its label names. Never write a digit or a number in words, and never make up "
    "a slot."
)


@dataclass
class Slots:
    values: dict[str, str] = field(default_factory=dict)  # "{n1}" -> "2"
    labels: dict[str, str] = field(default_factory=dict)  # "{n1}" -> "Suppressed: 2"
    # one figure, one slot: a value with the scale written after it ("1.2" before "M" is not
    # "1.2" before "k"), so a model can't move a slot from one scale to another
    _by_value: dict[tuple[str, str | None], str] = field(default_factory=dict)
    # the scales written right after each slot in the input ({None} when it stands bare): a
    # model may write a slot only with one of them ("{n1} crore" on a lakh is refused, PR #83)
    scales: dict[str, set[str | None]] = field(default_factory=dict)
    # 0.48 F3: the words that carry meaning the input says (a status, a direction), and the
    # status words each figure is always said beside: a model may not add, change or drop one
    meanings: set[str] = field(default_factory=set)
    beside: dict[str, set[str]] = field(default_factory=dict)
    _bare: set[str] = field(default_factory=set)

    def new(self, value: str, label: str) -> str:
        key = f"{{n{len(self.values) + 1}}}"
        self.values[key] = value
        self.labels[key] = label
        at = label.find(value)
        self.scales[key] = {scale_at(label, at + len(value)) if at >= 0 else None}
        self.meanings |= meaning.words(label)
        return key

    def text(self, text: str) -> str:
        """Free text with each number replaced by a slot; one value is one slot. Its words that
        carry meaning are noted, and the status each figure is said beside."""
        self.meanings |= meaning.words(text)
        out: list[str] = []
        for part in _PARTS.split(text):
            if not part or part.isspace():
                out.append(part)
                continue
            said = meaning.status(part)
            keys: list[str] = []

            def one(m: re.Match[str], keys: list[str] = keys) -> str:
                raw = m.group(0)
                lead = raw[: len(raw) - len(raw.lstrip())]
                val = raw.strip()
                after = scale_at(m.string, m.end())
                if (val, after) not in self._by_value:
                    self._by_value[val, after] = key = self.new(val, val)
                    self.scales[key] = {after}
                keys.append(self._by_value[val, after])
                return lead + self._by_value[val, after]

            out.append(_SPAN.sub(one, part))
            for k in keys:
                if said:
                    self.beside.setdefault(k, set()).update(said)
                else:
                    self._bare.add(k)
        return "".join(out)

    def back(self, text: str) -> str:
        """A filled text with each figure as its slot again (nothing noted, nothing new)."""
        for key, val in sorted(self.values.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            if val:
                text = text.replace(val, key)
        return text

    def needs(self, key: str) -> set[str]:
        """The status words a figure is always said beside (none when it is ever said bare)."""
        return set() if key in self._bare else set(self.beside.get(key) or ())

    def walk(self, x: Any) -> Any:
        """Every string in a JSON-like value through `text`, in order."""
        if isinstance(x, str):
            return self.text(x)
        if isinstance(x, list):
            return [self.walk(v) for v in x]
        if isinstance(x, dict):
            return {k: self.walk(v) for k, v in x.items()}
        return x

    def fill(self, text: str) -> tuple[str, list[str]]:
        """Slots -> the computed values; returns (text, slots it doesn't know)."""
        unknown: list[str] = []

        def one(m: re.Match[str]) -> str:
            if m.group(0) in self.values:
                v = self.values[m.group(0)]
                # #473: a verb already says the direction: "rose 6.7%", never "rose +6.7%"
                if v[:1] in "+-−" and len(v) > 1 and _MOVED.search(text[: m.start()]):
                    return v[1:]
                return v
            unknown.append(m.group(0))
            return m.group(0)

        return SLOT.sub(one, text), unknown


_MOVED = re.compile(
    r"\b(rose|risen|rising|fell|fallen|falling|grew|grown|growing|dropped|climbed|declined|"
    r"increased|decreased|jumped|slipped|gained|lost|shrank|up|down)(\s+by)?\s+$",
    re.I,
)


def used(text: str) -> set[str]:
    return {m.group(0) for m in SLOT.finditer(text)}


def meaning_problems(sentence: str, slots: Slots, allowed: str = "") -> list[str]:
    """0.48 F3: a word that carries meaning (a status, a direction) the input doesn't say
    ("meaning-word": added or changed), or a figure without the status it is always said beside
    ("dropped-meaning")."""
    out: list[str] = []
    if meaning.status(SLOT.sub(" ", sentence)) - slots.meanings - meaning.status(allowed):
        out.append("meaning-word")
    said = meaning.status(sentence)
    for k in used(sentence):
        need = slots.needs(k)
        if need and not (need & said):
            out.append("dropped-meaning")
            break
    return out


def problems(sentence: str, slots: Slots, allowed: str = "", *, meanings: bool = True) -> list[str]:
    """Why one sentence of the model's can't be shown ([] = it can): a slot it wasn't given, a
    digit outside a slot (one the owner typed in `allowed` excepted), a number in words that
    `allowed` doesn't have (#118); from 0.48 a word that carries meaning (a status, a direction)
    the input doesn't say, or a figure without the status it is always said beside; or a scale
    the figure doesn't wear ("{n1} crore" on a lakh)."""
    out: list[str] = meaning_problems(sentence, slots, allowed) if meanings else []
    _, unknown = slots.fill(sentence)
    if unknown:
        out.append("unknown-slot")
    bare = SLOT.sub(" ", sentence)
    allowed = SLOT.sub(" ", allowed)
    typed = {m.group(0) for m in re.finditer(r"\d[\d,.]*", allowed)}
    for m in re.finditer(r"\d[\d,.]*", bare):
        if m.group(0).rstrip(".,") not in {t.rstrip(".,") for t in typed}:
            out.append("digit")
            break
    if _word_numbers(bare) - _word_numbers(allowed) or multiples(bare) - multiples(allowed):
        out.append("number-word")
    if scale_problem(sentence, slots):
        out.append("unit")
    return out


def scale_problem(sentence: str, slots: Slots) -> bool:
    """A slot the model wrote with a scale after it that the input never gave that figure: a
    second scale on one that has its own ("{n1} crore" on ₹2 L), or a scale on a bare figure
    ("{n1} million" on 5). Checked on the slots, so "${n1}M" written back as given passes."""
    for m in SLOT.finditer(sentence):
        after = scale_at(sentence, m.end())
        if after is None or m.group(0) not in slots.values:
            continue
        if scale_of(slots.values[m.group(0)]) or after not in slots.scales.get(m.group(0), ()):
            return True
    return False


_BREAK = re.compile(r"(?<=[.!?])\s+(?=[\"'(*A-Z{\d])")


def sentences(line: str) -> list[str]:
    """A line split into sentences (slots hide decimals, so a full stop ends one)."""
    return [p for p in _BREAK.split(line) if p.strip()]


def keep_clean(
    text: str,
    slots: Slots,
    *,
    allowed: str = "",
    grounded_in: Any = None,
    extra: Callable[[str], bool] | None = None,
) -> tuple[str, int]:
    """The model's text with every sentence that breaks a slot rule dropped and the rest filled
    in; a filled sentence must also pass the numbers guard against `grounded_in` (the second
    line). Line breaks stay; a line left empty goes. Returns (text, sentences dropped)."""
    out_lines: list[str] = []
    dropped = 0
    for line in text.split("\n"):
        if not line.strip():
            out_lines.append("")
            continue
        m = re.match(r"^(\s*(?:[-*]|\d+\.)\s+)", line)
        lead = m.group(1) if m else ""
        body = line[len(lead) :]
        kept: list[str] = []
        for sent in sentences(body):
            filled, _ = slots.fill(sent)
            bad = problems(sent, slots, allowed)
            if not bad and grounded_in is not None and not numbers_grounded(filled, grounded_in):
                bad = ["numbers"]
            if not bad and extra is not None and not extra(filled):
                bad = ["extra"]
            if bad:
                dropped += 1
            else:
                kept.append(filled.strip())
        if kept:
            out_lines.append(lead + " ".join(kept))
    joined = "\n".join(out_lines)
    return re.sub(r"\n{3,}", "\n\n", joined).strip(), dropped


def clean_field(
    text: str, slots: Slots, *, allowed: str = "", only: Iterable[str] = ()
) -> str | None:
    """One short field (a title, an action): filled when every rule holds, else None. `only`:
    the slots this field may use (an action keeps its own figures)."""
    if problems(text, slots, allowed, meanings=False):  # a field's meaning: the caller's check
        return None
    if only and not used(text) <= set(only):
        return None
    return slots.fill(text)[0]
