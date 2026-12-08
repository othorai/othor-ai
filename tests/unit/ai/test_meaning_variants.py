# SPDX-License-Identifier: Apache-2.0
"""#318 (owner, 6 Dec 2026): a status or a direction said another way is read as its preset word,
so a model can't slip one past the checks by rewording it. Each new wording: kept when it says
what the computed facts say, dropped when it doesn't; and the ordinary sentences a brief and its
model write are judged as before."""

from __future__ import annotations

import pytest

from othor.ai import guards
from othor.ai.slots import Slots, problems
from othor.briefs.figures import Values, sentence
from othor.core import meaning

# wording -> the preset status it is read as
STATUS = {
    "on target": "on track",
    "on plan": "on track",
    "on schedule": "on track",
    "off target": "off track",
    "behind plan": "off track",
    "lagging": "off track",
    "slipping": "off track",
    "falling short": "off track",
    "missed the goal": "off track",
    "in danger": "at risk",
    "ahead of plan": "on track",
    "beat the goal": "on track",
    "above target": "on track",
    "below target": "below its goal",
    "in line with normal": "within its usual range",
    "normal range": "within its usual range",
    "within the normal range": "within its usual range",
}
# preset -> a status the facts could say instead
OTHER = {
    "on track": "off track",
    "off track": "on track",
    "at risk": "on track",
    "below its goal": "above the goal",
    "within its usual range": "above its usual range",
}


@pytest.mark.parametrize("said", sorted(STATUS))
def test_a_status_said_another_way_is_its_preset_word(said: str) -> None:
    preset = STATUS[said]
    assert meaning.status(f"Net revenue is {said}.") == {preset}
    # kept when the facts say the preset word, dropped when they say another status
    s = Slots()
    s.text(f"Net revenue · ₹56.7 Cr · {preset}")
    assert problems(f"Net revenue is {said} at {{n1}}.", s) == []
    s2 = Slots()
    s2.text(f"Net revenue · ₹56.7 Cr · {OTHER[preset]}")
    assert "meaning-word" in problems(f"Net revenue is {said} at {{n1}}.", s2)
    # the figure check of written reports reads it the same way
    vals = Values()
    vals.note(f"Net revenue · {preset} · ₹56.7 Cr")
    assert sentence(f"Net revenue is {said} at ₹56.7 Cr.", vals) is not None
    other = Values()
    other.note(f"Net revenue · {OTHER[preset]} · ₹56.7 Cr")
    assert sentence(f"Net revenue is {said} at ₹56.7 Cr.", other) is None
    assert guards.meaning_grounded(f"It is {said}.", {"goal": preset})
    assert not guards.meaning_grounded(f"It is {said}.", {"goal": OTHER[preset]})


@pytest.mark.parametrize(
    ("said", "sign"),
    [
        ("soared", 1),
        ("picked up", 1),
        ("doubled", 1),
        ("tripled", 1),
        ("plunged", -1),
        ("tumbled", -1),
        ("halved", -1),
        ("stepped down", -1),
    ],
)
def test_a_direction_said_another_way_is_checked_against_the_sign(said: str, sign: int) -> None:
    text = f"Collections {said} this week."
    assert guards.contradiction(text, guards.Computed(signs=(("Collections", sign),))) is None
    assert guards.contradiction(text, guards.Computed(signs=(("Collections", -sign),))) == (
        "direction"
    )


def test_not_a_status_or_a_move() -> None:
    # outside the usual range is no preset status, never "within"
    assert meaning.status("Orders are outside the normal range.") == set()
    assert meaning.status("Orders are above the normal range.") == {"above its usual range"}
    assert meaning.status("Visits are a lagging indicator of orders.") == set()
    # money at stake is still not a status
    assert meaning.status("₹1.4 Cr at risk; what it puts at risk") == set()
    # a person stepping down, a clause naming no number: not judged
    up = guards.Computed(signs=(("Collections", 1),))
    assert guards.contradiction("The head of sales stepped down.", up) is None
    # Sweep picked up a drop: two directions in one clause are not clear, so not judged
    assert guards.contradiction("Sweep picked up a drop in Collections.", up) is None


def test_ordinary_brief_sentences_are_judged_as_before() -> None:
    s = Slots()
    s.text("Net revenue is off track at ₹56.7 Cr against the ₹60 Cr goal. DSO was 44 d.")
    assert problems("Net revenue is off track at {n1} against {n2}.", s) == []
    assert problems("DSO was {n3}, close to plan.", s) == []
    assert problems("Collections stepped up to {n3} this week.", s) == []
    vals = Values()
    vals.note("Orders · 1,240 · within its usual range")
    assert sentence("Orders came in at 1,240, within its usual range.", vals) is not None


def test_beating_a_lower_is_better_goal_is_kept() -> None:
    # owner, 6 Dec 2026: an at-most goal met reads "on track", never dropped as "above the goal"
    vals = Values()
    vals.note("Dispatch time · 3.1 d · On track · below the goal")
    assert sentence("Dispatch time beat the goal at 3.1 d.", vals) is not None
    assert meaning.status("Orders are ahead of plan, above target.") == {"on track"}
