# SPDX-License-Identifier: Apache-2.0
"""Words match their figures (the demo review, owner 21 Dec 2026; `word_check`): every finding's
words on the sample company's 1 Nov night, and every item of the stored 1 Nov Leadership issue,
say "doubled", "tripled", "rose", "fell", "up from" … only where the figures they show agree.
The pre-fix spread words ("tripled" over 4.6 → 4.9 days) are kept as the case it must catch."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from othor.briefs.values import figure_style
from othor.engine import sweep_text
from tests.guards.word_check import problems

ROOT = Path(__file__).resolve().parents[2]
FIX = json.loads((ROOT / "tests/unit/engine/fixtures/findings_1nov.json").read_text())
ISSUE = json.loads((ROOT / "tests/fixtures/mail/issue_1nov.json").read_text())
HIDDEN = {"chart", "spark", "fingerprint", "detector", "tokens", "key", "ref", "info", "run"}


def _strings(o: Any) -> list[str]:
    if isinstance(o, dict):
        return [s for k, v in o.items() if k not in HIDDEN for s in _strings(v)]
    if isinstance(o, list):
        return [s for x in o for s in _strings(x)]
    return [o] if isinstance(o, str) and "{fig:" not in o else []


@pytest.mark.parametrize(
    "f", FIX["findings"], ids=lambda f: f"{f['detector']}:{f.get('breakdown_value') or ''}"
)
def test_a_findings_words_agree_with_its_figures(f: dict[str, Any]) -> None:
    assert problems(_strings(sweep_text.words(f, FIX["spec"]))) == []


@pytest.mark.parametrize(
    "item", ISSUE["items"], ids=lambda i: f"{i.get('detector')}:{i.get('fingerprint', '')[:6]}"
)
def test_a_brief_items_words_agree_with_its_figures(item: dict[str, Any]) -> None:
    assert problems(_strings(item)) == []


def test_the_brief_headline_agrees_with_its_figures() -> None:
    assert problems(_strings({k: ISSUE.get(k) for k in ("title", "line", "lead", "prose")})) == []


# the frozen demo's 1 Nov night: the spread measure ×3.7, the middle 80% about ×2
DEMO = {
    "unit": "days",
    "mean_prior": "4.122723",
    "mean_recent": "4.292975",
    "p10_prior": "3.668574",
    "p10_recent": "3.194950",
    "p90_prior": "4.511132",
    "p90_recent": "4.928322",
    "sd_prior": "0.332686",
    "sd_recent": "1.238298",
    "started": "2026-09-14",
}


def _spread() -> dict[str, Any]:
    f = next(
        x
        for x in FIX["findings"]
        if x["detector"] == "rising_variance" and x["breakdown_value"] == "Coimbatore"
    )
    return {**f, "slots": {**f["slots"], **DEMO}}


def test_it_catches_the_words_the_demo_showed_on_1_nov() -> None:
    old = [
        "Dispatch time spread at Coimbatore tripled from 14 Sep while the average held at 4.3 days",
        "The slowest tenth now take 4.9 days, up from 4.6 days.",
    ]
    got = problems(old)
    assert len(got) == 1 and '"tripled"' in got[0], got
    with figure_style("20"):  # a night sealed before figure style 21 wrote these
        sealed = problems(_strings(sweep_text.words(_spread(), FIX["spec"])))
    assert sealed and '"tripled"' in sealed[0]


def test_todays_spread_words_agree() -> None:
    assert problems(_strings(sweep_text.words(_spread(), FIX["spec"]))) == []


@pytest.mark.parametrize(
    "texts",
    [
        ["Receivables stepped up", "From ₹1.2 Cr to ₹0.9 Cr, held for 8 weeks."],
        ["Orders fell from 40% to 58% of the book."],
        ["Freight halved", "From ₹10 L to ₹9 L."],
        ["Dispatch time 4.1 days, up from 4.5 days."],
        [
            "Dispatch time spread at Coimbatore widened from 7 Sep",
            "The middle 80% now take 3.8 days to 4.2 days, against 3.7 days to 4.5 days before.",
        ],
        [
            "Dispatch time spread at Coimbatore narrowed",
            "The middle 80% now take 3.2 days to 4.9 days, against 3.7 days to 4.5 days before.",
        ],
    ],
)
def test_it_catches_a_word_its_figures_contradict(texts: list[str]) -> None:
    assert problems(texts)


@pytest.mark.parametrize(
    "texts",
    [
        [
            "Spread doubled from 7 Sep",
            "The middle 80% now take 3.2 days to 4.9 days, against 3.7 days to 4.5 days before.",
        ],
        [
            "Receivables stepped up in the week of 10 Aug",
            "From ₹0.7 Cr to ₹1.44 Cr, held for 12 weeks.",
        ],
        ["Four customers now hold 58% of the order book", "Up from 40% in April."],
        ["Net revenue moved −₹0.19 Cr from September to October: South −₹1.40 Cr, West +₹1.21 Cr."],
        ["It rose from 7 Sep to 14 Sep"],
        [
            "Dispatch time spread at Coimbatore widened from 7 Sep",
            "The middle 80% now take 3.2 days to 4.9 days, against 3.7 days to 4.5 days before.",
        ],
        [
            "Dispatch time spread narrowed",
            "The middle 80% now take 3.8 days to 4.2 days, against 3.7 days to 4.5 days before.",
        ],
    ],
)
def test_it_leaves_agreeing_words_alone(texts: list[str]) -> None:
    assert problems(texts) == []
