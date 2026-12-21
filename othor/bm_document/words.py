# SPDX-License-Identifier: Apache-2.0
"""One word, many ways to say it: a PDF from the Business Model's ⋯ menu showing how Othor AI
keeps the words that carry meaning when a model writes the sentence around them (owner, 6 Dec
2026).

For each preset word (`othor.core.meaning.STATUS` and `DIRECTION`, `values.WORDS`, the goal
wording `values.goal_words`): the word, the other ways of writing it the code already reads as
the same word, and what happens to a model's sentence that uses it. Every example's outcome is
worked out when the PDF is made by running the real checks on it (`othor.ai.slots.problems` for
a status, a dropped status and a typed figure; `othor.ai.guards.contradiction` for a direction
or "unchanged"), never written by hand; so is the table of everyday variants (`VARIANTS`, the one
list to extend), which says honestly which are recognised and which are not.

Short appendices: every kind of number through the one formatter (`values.figure`, in the
company's currency, its own numbers from its latest night) and the checks by their plain names.
Only names and computed results: no row from a source, no model.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import itertools
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from othor.ai import guards, slots
from othor.bm_document import build as bm_build
from othor.briefs import values
from othor.core import figtrace, fmt, meaning
from othor.engine import sweep_text
from othor.engine.forecast.goals_v2 import OFF_TRACK, ON_TRACK

TITLE = "One word, many ways to say it"

# Everyday ways a model might say a status or a direction, run through the real checks each
# time the PDF is made. Add a phrase here to see how Othor AI reads it.
VARIANTS: tuple[str, ...] = (
    "on target",
    "on plan",
    "on schedule",
    "ahead of plan",
    "behind plan",
    "off target",
    "lagging",
    "slipping",
    "falling short",
    "in danger",
    "beat the goal",
    "missed the goal",
    "above target",
    "below target",
    "in line with normal",
    "normal range",
    "within the normal range",
    "higher than usual",
    "lower than usual",
    "above average",
    "went up",
    "climbed",
    "surged",
    "soared",
    "jumped",
    "picked up",
    "went down",
    "dipped",
    "slid",
    "plunged",
    "tumbled",
    "fell sharply",
    "flat",
    "held steady",
    "stayed the same",
    "no change",
    "₹1.4 Cr at risk",
)

# --- when each preset word is worked out -------------------------------------------------------

# keyed by `values.WORDS`; a new word there fails the test until it says when it is used
WHEN: dict[str, str] = {
    "usual.within": "The latest figure sits inside the range the number usually moves in, "
    "worked out from its own history.",
    "usual.below": "The latest figure is under the lowest point of its usual range.",
    "usual.above": "The latest figure is over the highest point of its usual range.",
    "usual.below.short": "As usual.below, said short for a second number in one sentence "
    '("gross margin 1.9 points below").',
    "usual.above.short": "As usual.above, said short for a second number in one sentence "
    '("freight 4% above").',
    "goal.off": f"The goal is unlikely to be met: {OFF_TRACK}% likely or less, or the whole "
    "likely range for the goal's date misses the target.",
    "goal.risk": f"The goal could go either way: between {OFF_TRACK}% and {ON_TRACK}% likely, "
    "or the target sits inside the likely range.",
    "goal.ok": f"The goal is likely to be met: {ON_TRACK}% likely or more, or the whole likely "
    "range reaches the target. Its tag on the brief and the Business Model reads “On track”.",
    "goal.wide": "The goal's likely figure reaches the target, but its likely range is wide "
    "enough to cross it. Shown in amber, as At risk is.",
    "good_news": "A number stepped to a new level in the direction you marked as good, with "
    "no money at risk.",
    "unchanged": "A number is the same as the period before, once rounded the way it is shown.",
}

# keyed by the phrase `meaning.STATUS` says (lower case, "its" for the/its/their)
STATUS_WHEN: dict[str, str] = {
    "off track": WHEN["goal.off"],
    "at risk": WHEN["goal.risk"],
    "on course": WHEN["goal.ok"].split(" Its tag")[0],
    "on track": f"A goal that is likely to be met ({ON_TRACK}% likely or more), or a headline "
    "number on track for its goal.",
    "good news": WHEN["good_news"],
    "within its usual range": WHEN["usual.within"],
    "above its usual range": WHEN["usual.above"],
    "below its usual range": WHEN["usual.below"],
    "above its goal": "The figure is over its goal's target.",
    "below its goal": "The figure is under its goal's target.",
}

# what a model's sentence is said to have done when a check leaves it out
WHY = {
    "meaning-word": "it says a status the numbers don’t say",
    "dropped-meaning": "it leaves out the status this figure always comes with",
    "digit": "it types a figure itself",
    "number-word": "it writes a figure in words",
    "unknown-slot": "it uses a figure it wasn’t given",
    "direction": "it says the number moved the other way",
    "steady": "it says the number stayed the same when it moved",
    "offset": "it says parts cancelled out when none did",
}

# --- reading the code's own word lists ---------------------------------------------------------

_GROUP = re.compile(r"\(\?:([^()]*)\)(\??)")
_LOOK = re.compile(r"\(\?<?[!=][^()]*\)")


def expand_raw(pattern: str) -> list[str]:
    """Every phrase a word pattern says, as written: "stepped (?:up|down)" → ["stepped up",
    "stepped down"]; an optional group gives the phrase with and without it."""
    parts = _GROUP.split(_LOOK.sub("", pattern))
    fixed = parts[0::3]
    choices = [
        g.split("|") + ([""] if opt else [])
        for g, opt in zip(parts[1::3], parts[2::3], strict=True)
    ]
    out = []
    for pick in itertools.product(*choices):
        text = "".join(a + b for a, b in itertools.zip_longest(fixed, pick, fillvalue=""))
        text = " ".join(text.split())
        if text not in out:
            out.append(text)
    return out


def variant_ways(preset: str) -> list[str]:
    """The other ways of writing a preset status word the code reads as it (#318), each with
    "the" for the/its/their."""
    out: list[str] = []
    for pattern, word in meaning.VARIANTS:
        if word != preset:
            continue
        for t in expand_raw(pattern):
            t = re.sub(r"\b(?:its|their)\b", "the", t)
            if t not in out:
                out.append(t)
    return out


def expand(pattern: str) -> list[str]:
    """The preset words a pattern says: "the", "its" and "their" read as one ("its")."""
    out: list[str] = []
    for t in expand_raw(pattern):
        if (w := meaning._norm(t)) not in out:
            out.append(w)
    return out


def expand_all(patterns: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for p in patterns:
        out += [w for w in expand(p) if w not in out]
    return out


def ways_of(pattern: str) -> dict[str, list[str]]:
    """Each preset word of a pattern and the ways of writing it the code reads as that word."""
    out: dict[str, list[str]] = {}
    for t in expand_raw(pattern):
        out.setdefault(meaning._norm(t), []).append(t)
    for word, ways in out.items():
        ways += [w for w in variant_ways(word) if w not in ways]
    return out


def guard_words(way: str) -> list[str]:
    """The words the direction check reads as up (or down), from its own list."""
    src = guards._UP if way == "up" else guards._DOWN
    return [w for w in src.split("|") if w]


# --- running the real checks -------------------------------------------------------------------


def check_status(fact: str, said: str) -> tuple[str, list[str]]:
    """A model's sentence `said` (with figures as the fact writes them) against the computed
    fact, through the checks a brief's written sentences go through: (the sentence as shown,
    why it is left out; [] when it is kept)."""
    s = slots.Slots()
    s.text(fact)
    slotted = s.back(said)
    return s.fill(slotted)[0], slots.problems(slotted, s)


def check_move(said: str, sign: int, subject: str) -> list[str]:
    """A model's sentence about `subject` against the worked-out direction (+1 up, -1 down,
    0 unchanged): why it is left out, [] when it is kept."""
    why = guards.contradiction(said, guards.Computed(signs=((subject, sign),)))
    return [why] if why else []


def verdict(problems: list[str]) -> str:
    if not problems:
        return "Kept"
    return "Left out: " + WHY.get(problems[0], problems[0])  # the first reason the check gives


def classify(phrase: str) -> tuple[str, str]:
    """How the checks read an everyday phrase: (read as, what happens to a sentence with it)."""
    said = sorted(meaning.status(phrase))
    if said:
        return (
            "The same as “" + "”, “".join(said) + "”",
            "Kept only when the worked-out status is the same.",
        )
    if "at risk" in meaning.words(phrase):
        return (
            "Money at stake, not a status",
            "Not read as a goal’s status; the amount is checked as a figure.",
        )
    sentence = f"Orders {phrase}."
    reads_up = check_move(sentence, -1, "Orders") == ["direction"]
    reads_down = check_move(sentence, 1, "Orders") == ["direction"]
    if reads_up or reads_down:
        way = "up" if reads_up else "down"
        return (
            f"A move {way}",
            "Kept unless the worked-out change went the other way.",
        )
    if check_move(sentence, 1, "Orders") == ["steady"]:
        return ("No change", "Kept only when the number didn’t move.")
    if guards._polarity(phrase):
        return (
            "A move, beside a plan or goal",
            "Not checked as a direction, since it may be about the plan; its figures still are.",
        )
    return ("Not recognised", "Not checked as a status or a direction; its figures still are.")


def unrecognised() -> list[str]:
    """The everyday phrases the checks don't read as a status or a direction (a gap to watch)."""
    return [v for v in VARIANTS if classify(v)[0] == "Not recognised"]


# --- the document ------------------------------------------------------------------------------


@dataclass
class Table:
    head: tuple[str, ...]
    rows: list[tuple[str, ...]]
    title: str = ""
    intro: str = ""
    widths: tuple[int, ...] = ()  # each column's share of the width, in percent


@dataclass
class Example:
    label: str  # "Worked out", "Othor AI writes", …
    text: str
    verdict: str = ""  # "Kept", "Left out: …"; "" for the computed fact


@dataclass
class Card:
    word: str
    ways: str  # the other ways of writing it the code reads as the same word
    when: str
    examples: list[Example] = field(default_factory=list)


@dataclass
class Part:
    number: str
    title: str
    intro: str
    cards: list[Card] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)


@dataclass
class Format:
    unit: str
    row: tuple[str, ...]


@dataclass
class WordsDoc:
    company: str
    currency: str
    made_on: dt.date
    parts: list[Part]
    formats: list[Format]
    app_version: str
    note: str = ""
    figure_style: str = values.FIGURE_STYLE
    intro: tuple[str, ...] = ()

    @property
    def title(self) -> str:
        return TITLE

    @property
    def subtitle(self) -> str:
        return f"How Othor AI keeps its words · {self.company} · {bm_build.fmt_long(self.made_on)}"

    @property
    def footer(self) -> str:
        return (
            f"{self.company} · {TITLE} · {bm_build.fmt_long(self.made_on)} · figure style "
            f"{self.figure_style} · Othor AI {self.app_version}"
        )

    @property
    def file_name(self) -> str:
        return bm_build.safe_name(f"{self.company} · Words Othor AI uses.pdf")

    def texts(self) -> list[str]:
        """Every text the reader sees, for the tests."""
        out = [self.title, self.subtitle, self.footer, self.note, *self.intro]
        for p in self.parts:
            out += [p.title, p.intro]
            for c in p.cards:
                out += [c.word, c.ways, c.when]
                out += [x for e in c.examples for x in (e.label, e.text, e.verdict)]
            for t in p.tables:
                out += [t.title, t.intro, *t.head]
                out += [c for row in t.rows for c in row]
        return [t for t in out if t]


INTRO = (
    "Some words in a brief carry meaning on their own: a goal is off track, a number is within "
    "its usual range, sales rose. Othor AI works each of these out from {name}’s numbers every "
    "night, the same way each time.",
    "Othor AI also writes the sentences around the figures, and a sentence can say the same "
    "word in other ways. This shows, for each word, the other ways Othor AI reads as the same "
    "word, and what happens to a sentence that uses one: it is kept when it says what the "
    "numbers say, and left out when it doesn’t. Every Kept and Left out below was worked out by "
    "running Othor AI’s own checks on the example as this PDF was made.",
)
NOTE = (
    "Since 0.48 (4 December 2026), these words and the figures beside them are stored as "
    "places to fill, not as finished text, and are filled in each time a page, email or PDF is "
    "shown. So a brief or finding made earlier always reads with today’s words and figures; "
    "what was stored is kept as it was."
)

# --- 1 · how a sentence is checked -------------------------------------------------------------


def how_part() -> Part:
    fact = "Orders · 1,240 this week · within its usual range"
    ex = [Example("Worked out", fact)]
    for said in (
        "Orders came in at 1,240, within the usual range.",
        "Orders came in at 1,240, above the usual range.",
        "Orders came in at 1,240.",
        "Orders came in at about 1,250, within the usual range.",
    ):
        shown, why = check_status(fact, said)
        ex.append(Example("Othor AI writes", shown, verdict(why)))
    moved = [Example("Worked out", "Orders · up 6% on the week before")]
    for said in ("Orders rose this week.", "Orders fell this week.", "Orders held steady."):
        moved.append(Example("Othor AI writes", said, verdict(check_move(said, 1, "Orders"))))
    return Part(
        "1",
        "How a sentence is checked",
        "Each figure reaches Othor AI as a place to fill, never as a number to copy, and the "
        "status words beside it come with it. A sentence Othor AI writes is checked before "
        "anyone sees it. It is left out when it changes a status, adds one, or drops the one "
        "its figure always comes with; when it types a figure of its own; or when it says a "
        "number moved the other way. The brief then shows Othor AI’s own wording for that line.",
        [
            Card("A status", "", "", ex),
            Card("A direction", "", "", moved),
        ],
    )


# --- 2 · status words --------------------------------------------------------------------------

GOAL = ("Net revenue", "inr", Decimal("567000000"), Decimal("600000000"))
# the word a model might put in its place, to show a changed status
CONTRARY = {
    "off track": "on track",
    "at risk": "on track",
    "on course": "off track",
    "on track": "off track",
    "good news": "off track",
    "within its usual range": "above its usual range",
    "above its usual range": "within its usual range",
    "below its usual range": "within its usual range",
    "above its goal": "below the goal",
    "below its goal": "above the goal",
}


def _fact_and_line(word: str) -> tuple[str, str]:
    """The computed fact a status word sits in, and a sentence a model writes around it (with
    `{w}` for the word)."""
    name, unit, p, t = GOAL
    if word in ("off track", "at risk", "on course", "on track"):
        gw = values.goal_words(unit, p, t)
        proj, target = values.goal_figure(unit, p, t), values.goal_figure(unit, t, t)
        return (
            f"{name} this year · {gw} · {word.capitalize()}",
            f"{name} is heading for {proj} against the {target} goal, {{w}}.",
        )
    if "usual range" in word:
        return (f"Orders · 1,240 this week · {word}", "Orders came in at 1,240, {w}.")
    if "goal" in word:
        n = "1,520" if word.startswith("above") else "1,310"
        return (f"Orders · {n} this month · {word}", f"Orders reached {n} this month, {{w}}.")
    return (
        f"Gross margin · stepped up to 38% · {word}",
        "Gross margin stepped up to 38%, which is {w}.",
    )


def status_card(word: str, ways: list[str], when: str) -> Card:
    fact, line = _fact_and_line(word)
    other = [w for w in ways if w != word]
    ex = [Example("Worked out", fact)]
    alt = variant_ways(word)[:1] or other[-1:]
    for w in [word, *alt]:
        shown, why = check_status(fact, line.format(w=w))
        ex.append(Example("Othor AI writes", shown, verdict(why)))
    shown, why = check_status(fact, line.format(w=CONTRARY.get(word, "off track")))
    ex.append(Example("Othor AI writes", shown, verdict(why)))
    plain = re.sub(r",? (?:which is )?\{w\}", "", line)
    shown, why = check_status(fact, plain)
    ex.append(Example("Othor AI writes", shown, verdict(why)))
    if word == "at risk":
        ex.append(
            Example(
                "Also",
                "After an amount (“₹1.4 Cr at risk”) or a verb (“what it puts at risk”) it says "
                "what is at stake, not a goal’s status"
                + (" (read here as a status)" if meaning.status("₹1.4 Cr at risk") else "."),
            )
        )
    shown_ways = ", ".join(f"“{w}”" for w in other) if other else "Only this way."
    return Card(word, shown_ways, when, ex)


def steady_card() -> Card:
    word = figtrace.WORDS.get("unchanged", "unchanged")
    ex = [Example("Worked out", "Dispatch time · 3.1 days · the same as the week before")]
    for said, sign in (
        (f"Dispatch time was {word} this week.", 0),
        ("Dispatch time held steady this week.", 0),
        (f"Dispatch time was {word} this week.", 1),
    ):
        why = check_move(said, sign, "Dispatch time")
        label = "Othor AI writes" if sign == 0 else "If it had moved"
        ex.append(Example(label, said, verdict(why)))
    ways = ", ".join(
        f"“{w}”" for w in ("no change", "stayed the same", "held steady", "flat", "stable")
    )
    return Card(word, ways, WHEN["unchanged"], ex)


def status_part() -> Part:
    cards = []
    for pattern in meaning.STATUS:
        for word, ways in ways_of(pattern).items():
            cards.append(
                status_card(
                    word, ways, STATUS_WHEN.get(word, "A status worked out from the numbers.")
                )
            )
    cards.append(steady_card())
    in_status = set(expand_all(meaning.STATUS))
    rest = [
        (said, WHEN.get(k, ""))
        for k, said in figtrace.WORDS.items()
        if meaning._norm(said) not in in_status and k != "unchanged"
    ]
    tables = []
    if rest:
        tables.append(
            Table(
                ("Word", "When Othor AI says it"),
                rest,
                "Also on the brief and every page",
                "Tags written beside a figure; inside a sentence they read as the word above.",
                (30, 70),
            )
        )
    return Part(
        "2",
        "Status words",
        "Each status word: the other ways of writing it Othor AI reads as the same word, when "
        "it is worked out, and what happens to sentences that use it.",
        cards,
        tables,
    )


# --- 3 · direction words -----------------------------------------------------------------------


def _way(word: str) -> str | None:
    if check_move(f"Orders {word}.", -1, "Orders") == ["direction"]:
        return "up"
    if check_move(f"Orders {word}.", 1, "Orders") == ["direction"]:
        return "down"
    return None


def direction_rows() -> list[tuple[str, str, str, str]]:
    """(word, which way it reads, if the number went up, if it went down) for each preset
    direction word, each outcome from the direction check."""
    out = []
    for w in expand_all(meaning.DIRECTION):
        said = f"Orders {w} this week."
        out.append(
            (
                w,
                {"up": "Up", "down": "Down"}.get(_way(w) or "", "Not read as a move"),
                verdict(check_move(said, 1, "Orders")),
                verdict(check_move(said, -1, "Orders")),
            )
        )
    return out


def direction_part() -> Part:
    preset = set(expand_all(meaning.DIRECTION))
    groups = []
    for way in ("up", "down"):
        extra = [w for w in guard_words(way) if w not in preset]
        groups.append(
            (
                f"Read as {way}",
                ", ".join(w for w in expand_all(meaning.DIRECTION) if _way(w) == way),
                ", ".join(extra),
            )
        )
    return Part(
        "3",
        "Direction words",
        "Words that say which way a number moved. Othor AI checks each against the worked-out "
        "change: below, “Orders … this week” where orders went up, and where they went down. "
        "A clause with not, could, a plan or a goal in it is not judged on its direction.",
        [],
        [
            Table(
                ("Word", "Reads as", "If orders went up", "If orders went down"),
                direction_rows(),
                "Each direction word",
                widths=(16, 16, 34, 34),
            ),
            Table(
                ("", "Preset words", "Also read the same way"),
                groups,
                "The other ways of saying it",
                "Every word the direction check reads, from its own list.",
                (14, 30, 56),
            ),
        ],
    )


# --- 4 · goals ---------------------------------------------------------------------------------

GoalExample = tuple[str, str | None, str, str, str, bool]  # name, unit, projection, target, …


def _goal_status(tone: str, wide: bool) -> str:
    if wide:
        return figtrace.WORDS["goal.wide"]
    return figtrace.WORDS[{"off": "goal.off", "risk": "goal.risk"}.get(tone, "goal.ok")]


def _tone(g: dict[str, Any]) -> tuple[str, bool]:
    from othor.briefs import assemble

    line = assemble.goal_lines({"metrics": {}}, [g["key"]], [g])[0]
    return line["tone"], bool(line.get("wide"))


def goal_part(goal: GoalExample | None) -> Part:
    examples = []
    cases = [
        ("Net revenue this year", "inr", "560000000", "600000000", "540000000", "580000000"),
        ("Net revenue this year", "inr", "584000000", "600000000", "560000000", "612000000"),
        ("Net revenue this year", "inr", "640000000", "600000000", "620000000", "660000000"),
        ("Dispatch time by 31 Mar", "days", "3.1", "3.5", "1.0", "5.1"),
    ]
    for name, unit, p, t, lo, hi in cases:
        g = {
            "key": "g",
            "metric": "m",
            "by": "2027-03-31",
            "target": t,
            "projection": p,
            "lower": lo,
            "upper": hi,
            "direction": "at_most" if unit == "days" else "at_least",
        }
        tone, wide = _tone(g)
        examples.append((f"{name} · {values.goal_words(unit, p, t)}", _goal_status(tone, wide)))
    if goal is not None:
        name, unit, p, t, tone, wide = goal
        examples.insert(
            0, (f"{name} · {values.goal_words(unit, p, t)} (yours)", _goal_status(tone, wide))
        )
    name, unit, p, t = GOAL
    gw = values.goal_words(unit, p, t)
    fact = f"{name} this year · {gw} · Off track"
    rows = []
    for said in (
        f"{name}: {gw}, off track.",
        f"{name} is tracking {values.goal_figure(unit, p, t)}, off track.",
        f"{name}: {gw}, at risk.",
    ):
        shown, why = check_status(fact, said)
        rows.append((shown, verdict(why)))
    return Part(
        "4",
        "The goal line",
        "Every goal reads one way, on every page, email and PDF and in Othor AI’s answers: "
        "at today’s pace, the figure the goal is heading for, against the goal’s target, each "
        "with the target’s own decimals and unit. Its tag is worked out beside it.",
        [],
        [
            Table(("The goal line", "Its tag"), examples, "Examples", widths=(74, 26)),
            Table(
                ("Othor AI writes", "What happens"),
                rows,
                "Other ways of saying it",
                f"Worked out: {fact}.",
                (60, 40),
            ),
        ],
    )


# --- 5 · everyday variants ---------------------------------------------------------------------


def variants_part() -> Part:
    rows = [(f"“{v}”", *classify(v)) for v in VARIANTS]
    return Part(
        "5",
        "Other common ways of saying it",
        "Everyday phrases a writer might use, each run through Othor AI’s checks as this PDF "
        "was made. Not recognised means the checks don’t read it as a status or a direction: a "
        "sentence with it is kept if its figures are right.",
        [],
        [Table(("Phrase", "Read as", "What happens"), rows, widths=(24, 30, 46))],
    )


# --- appendix A · number formats ---------------------------------------------------------------

# (unit, what it is, value, before): before is the earlier figure a change is measured from
EXAMPLES: tuple[tuple[str, str, str, str], ...] = (
    ("inr", "Money, a crore or more", "46200000", "60200000"),
    ("inr", "Money, a lakh or more", "345000", "318000"),
    ("inr", "Money, under a lakh", "850", "810"),
    ("inr", "Money, a small amount", "3.62", "3.40"),
    ("inr_per_metre", "Money for each metre", "38.5", "36.9"),
    ("count", "A count", "1234567", "1190500"),
    ("metres", "Metres", "175436", "168210"),
    ("days", "Days", "45.3", "43"),
    ("hours", "Hours", "6.5", "6.2"),
    ("percent", "A percent", "0.384", "0.364"),
    ("ratio", "A share of a whole (0 to 1)", "0.0612", "0.0571"),
    ("ratio", "A multiple (more than 1)", "2.9", "2.6"),
)
FORMAT_HEAD = ("Kind of number", "On a tile", "On a card", "In a sentence", "A change", "In %")
FORMAT_WIDTHS = (25, 15, 15, 16, 15, 14)


def format_rows(currency: str) -> list[Format]:
    out = []
    with fmt.money_style(currency):
        for unit, what, v, before in EXAMPLES:
            if unit == "inr" and currency != "INR":
                what = what.replace("a crore", "a million").replace("a lakh", "a thousand")
            a, b = Decimal(before), Decimal(v)
            out.append(
                Format(
                    unit,
                    (
                        what,
                        values.figure(unit, b),
                        values.figure(unit, b, "card"),
                        values.figure(unit, b, "said"),
                        values.figure(unit, b - a, "change", among=(a, b)),
                        values.figure(unit, (b - a) / a, "relative", among=(a, b)),
                    ),
                )
            )
    return out


def format_part(
    company: str, currency: str, numbers: list[tuple[str, str | None, str]]
) -> tuple[Part, list[Format]]:
    tables = []
    formats: list[Format] = []
    for cur in (["INR"] + ([currency] if currency != "INR" else []))[::-1]:
        rows = format_rows(cur)
        formats += rows
        money = "rupees" if cur == "INR" else fmt.SYMBOL.get(cur, cur)
        tables.append(
            Table(
                FORMAT_HEAD,
                [f.row for f in rows if cur == "INR" or f.unit == "inr"],
                f"Every kind of number, in {money}" if cur == "INR" else f"Money in {money}",
                (
                    "A tile shows the figure as short as it can be read; a card keeps one more "
                    "place where it matters; a sentence spells out days and hours. A change "
                    "keeps the number’s own unit, and a share moves in points, never in a "
                    "percent of itself. Money rounds to three figures, in crore, lakh or "
                    "rupees, with digits grouped the Indian way."
                    if cur == "INR"
                    else f"{company} works in {cur}: money is written in millions, thousands "
                    "or whole units."
                ),
                FORMAT_WIDTHS,
            )
        )
    if numbers:
        rows2 = []
        with fmt.money_style(currency):
            for name, unit, raw in numbers:
                rows2.append(
                    (
                        name,
                        bm_build.UNIT_NAME.get(unit or "count", unit or "a count"),
                        values.figure(unit, raw),
                        values.figure(unit, raw, "card"),
                        values.figure(unit, raw, "said"),
                    )
                )
        tables.insert(
            0,
            Table(
                ("Your number", "Unit", "On a tile", "On a card", "In a sentence"),
                rows2,
                "Your numbers, last night",
                f"{company}’s numbers from its latest night, written as every page writes them.",
                (34, 14, 17, 17, 18),
            ),
        )
    part = Part(
        "A",
        "How numbers are written",
        "One way to write each kind of number, the same on every page, in emails and PDFs, and "
        "in Othor AI’s answers.",
        [],
        tables,
    )
    return part, formats


# --- appendix B · checks -----------------------------------------------------------------------


def checks_part() -> Part:
    rows = [
        (sweep_text.name_of(k), sweep_text.CATCHES[k], sweep_text.short_of(k))
        for k in sweep_text.LABELS
        if k in sweep_text.CATCHES
    ]
    rows.append(
        (
            sweep_text.OUTSIDE_WORDS["label"],
            sweep_text.OUTSIDE_WORDS["catches"],
            sweep_text.OUTSIDE_WORDS["short"],
        )
    )
    return Part(
        "B",
        "Sweep’s checks",
        "The checks Sweep runs every night, by the names shown on Sweep, the brief and a "
        "finding’s card.",
        [],
        [Table(("Check", "What it finds", "On Sweep’s squares"), rows, widths=(28, 54, 18))],
    )


# --- the builder -------------------------------------------------------------------------------


def content(
    company: str,
    currency: str,
    made_on: dt.date,
    *,
    numbers: list[tuple[str, str | None, str]] | None = None,
    goal: GoalExample | None = None,
) -> WordsDoc:
    """The document from the code's lists and checks, with the company's own numbers and goal
    as examples (name, unit, the computed value) when it has had a night."""
    import othor

    fp, formats = format_part(company, currency, list(numbers or []))
    return WordsDoc(
        company=company,
        currency=currency,
        made_on=made_on,
        parts=[
            how_part(),
            status_part(),
            direction_part(),
            goal_part(goal),
            variants_part(),
            fp,
            checks_part(),
        ],
        formats=formats,
        app_version=othor.__version__,
        note=NOTE,
        intro=tuple(p.format(name=company.rstrip(".")) for p in INTRO),
    )


NUMBERS_SHOWN = 16  # the company's own numbers listed as examples, headline numbers first


def build(s: Any, settings: Any, company: Any, today: dt.date) -> WordsDoc:
    """For the company signed in (call inside its tenant scope): its latest night's stored tiles
    and goal forecasts, as the Business Model page reads them."""
    from othor.briefs import assemble
    from othor.web import ontology_view as ov

    rd = ov.run_data(s, settings)
    numbers: list[tuple[str, str | None, str]] = []
    goal: GoalExample | None = None
    if rd.run is not None:
        metrics = rd.spec.get("metrics", {})
        order = list(rd.spec.get("order") or [])
        rank = {k: i for i, k in enumerate(order)}
        keys = sorted(
            metrics, key=lambda k: (0 if metrics[k].get("headline") else 1, rank.get(k, 999), k)
        )
        for k in keys:
            if len(numbers) >= NUMBERS_SHOWN:
                break
            t = ov.tile_for(rd, k)
            if t is None or t.get("raw") in (None, "", "None"):
                continue
            numbers.append((str(metrics[k].get("name") or k), metrics[k].get("unit"), t["raw"]))
        for g in rd.goals:
            if g.get("projection") is None or g.get("target") is None:
                continue
            line = assemble.goal_lines(rd.spec, [g["key"]], [g])
            if not line:
                continue
            m = metrics.get(g.get("metric"), {})
            goal = (
                str(m.get("name") or g.get("metric")),
                m.get("unit"),
                str(g["projection"]),
                str(g["target"]),
                line[0]["tone"],
                bool(line[0].get("wide")),
            )
            break
    return content(company.name, company.currency or "INR", today, numbers=numbers, goal=goal)


# --- PDF ---------------------------------------------------------------------------------------


def pdf_html(doc: WordsDoc) -> str:
    from othor.bm_document.write import css_string, env
    from othor.web.brief_pdf import FONTS

    return env.get_template("words.html").render(
        doc=doc,
        footer=css_string(doc.footer),
        paper="A4" if doc.currency == "INR" else "letter",
        fonts={p.stem: p.as_uri() for p in sorted(FONTS.glob("Inter-*.ttf"))},
    )


def to_pdf(doc: WordsDoc) -> bytes:
    import weasyprint  # type: ignore[import-untyped]

    from othor.bm_document.write import HERE
    from othor.web.brief_pdf import LocalOnlyFetcher, fonts_dated

    html = pdf_html(doc)
    ident = hashlib.sha256(html.encode()).digest()[:16]
    with fonts_dated(doc.made_on):
        return bytes(
            weasyprint.HTML(
                string=html, base_url=str(HERE), url_fetcher=LocalOnlyFetcher()
            ).write_pdf(pdf_identifier=ident, uncompressed_pdf=False)
        )
