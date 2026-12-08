# SPDX-License-Identifier: Apache-2.0
"""#198 (0.42.3): a suggested brief shown since before a finding's wording was fixed read
"3,872 policies in sud_life have no matching collection in sud_life". Each night its reasons are
refreshed to that night's finding titles with exactly the same figures; no model call."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

from othor.briefs.drafts import refresh_evidence, suggest

OLD = "3,872 policies in sud_life have no matching collection in sud_life after 30 days"
NEW = "3,872 policies in issuance have no matching collection in collections after 30 days"


def test_a_reason_takes_tonights_title_with_the_same_figures() -> None:
    titles = [NEW, "Partner bank A has issued no policy in 9 days, against every 2 days before"]
    assert refresh_evidence([OLD], titles) == [NEW]


def test_a_reason_reads_the_latest_nights_finding() -> None:
    """0.47.2 (ABG, 4 Dec): the suggested brief "Plant quality" still said "Tumakuru doubled
    from 14 Sep, average 95.7%" while Sweep's finding said 26 Oct, 93.6%: a reason whose figures
    moved kept its old ones. It takes tonight's title of the same finding, known by its words."""
    old = "First-pass rate at Tumakuru Plant doubled its swings from 14 Sep, average 95.7%"
    titles = [
        "First-pass rate at Tumakuru Plant doubled its swings from 26 Oct, average 93.6%",
        "Dispatch time at Tumakuru Plant stepped up 1.2 days from 3 Nov",
        "Net revenue fell ₹1.4 Cr in South",
    ]
    assert refresh_evidence([old], titles) == [titles[0]]
    # two titles as close: no guess
    twin = titles[0].replace("26 Oct", "2 Nov")
    assert refresh_evidence([old], [titles[0], twin]) == [old]


def test_a_reason_stays_when_no_single_title_has_its_figures() -> None:
    keep = "Bancassurance is 61% of new premium"
    assert refresh_evidence([keep], [NEW]) == [keep]
    # the count changed tonight: the same finding by its words, so tonight's figures (0.47.2,
    # ABG 4 Dec: "Tumakuru doubled from 14 Sep, average 95.7%" beside Sweep's 26 Oct, 93.6%)
    assert refresh_evidence([OLD], [NEW.replace("3,872", "3,901")]) == [
        NEW.replace("3,872", "3,901")
    ]
    # two titles with the same figures: no guess
    assert refresh_evidence([OLD], [NEW, NEW.replace("issuance", "renewals")]) == [OLD]
    # a reason with no figure is never swapped
    assert refresh_evidence(["Collections lag issuance"], [NEW]) == ["Collections lag issuance"]
    # already tonight's words
    assert refresh_evidence([NEW], [NEW]) == [NEW]


class _Session:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows

    def scalars(self, _q: Any) -> Any:
        return SimpleNamespace(all=lambda: self.rows)


class _NoModel:
    def complete(self, *_a: Any, **_k: Any) -> Any:  # three are shown: no new draft is asked for
        raise AssertionError("no model call while three suggestions are shown")


def test_the_nightly_suggest_refreshes_the_shown_rows_without_a_model() -> None:
    rows = [SimpleNamespace(question=f"q{i}", evidence=[OLD] if i == 1 else []) for i in range(3)]
    out = suggest(_Session(rows), _NoModel(), uuid.uuid4(), {}, "", [NEW], [])  # type: ignore[arg-type]
    assert out == rows
    assert rows[1].evidence == [NEW]


def test_where_a_suggestion_came_from_uses_todays_names() -> None:
    """0.47.2 (ABG, 4 Dec): the card said "From: Sweep · Ontology"; the Ontology is the
    Business Model on every screen."""
    from othor.briefs.drafts import from_label

    assert from_label(["Sweep", "Ontology"]) == "Sweep · Business Model"
    assert from_label(["sweep", "goals", "your message"]) == "Sweep · Your goals · Your business"
    assert from_label(["ontology", "Business Model"]) == "Business Model"
    assert from_label([]) == ""


# #327 (a demo, 7 Dec 2026): "Margin and discounts" listed "Rework hours in Nashik Plant stepped
# up in the week of 12 Oct" three times; "Plant quality" listed the Tumakuru line twice; two
# suggestions were named "Plant quality" beside a brief already called that.
REWORK = "Rework hours in Nashik Plant stepped up in the week of 12 Oct"
MARGIN = "Gross margin in Nashik Plant fell 3.1 points in the week of 12 Oct"
SPEC = {
    "metrics": {
        "gross_margin": {"name": "Gross margin", "family": "margin", "status": "active"},
        "discount_rate": {"name": "Discount rate", "family": "margin", "status": "active"},
        "rework_hours": {"name": "Rework hours", "family": "quality", "status": "active"},
    }
}
ABOUT = {REWORK: "rework_hours", MARGIN: "gross_margin"}


def test_a_reason_takes_a_title_only_about_its_own_number() -> None:
    """The word match (0.47.2) took any title with two words in common ("Nashik", "Plant",
    "week", "Oct"): a margin reason whose figures moved became the rework finding. It must name
    the title's number."""
    old = "Gross margin in Nashik Plant fell 2.4 points in the week of 5 Oct"
    named = {t: SPEC["metrics"][m]["name"] for t, m in ABOUT.items()}
    assert refresh_evidence([old], [REWORK], named) == [old]
    assert refresh_evidence([old], [REWORK, MARGIN], named) == [MARGIN]


def test_each_reason_once() -> None:
    a = "Rework hours in Nashik Plant stepped up 12% in the week of 5 Oct"
    b = "Rework hours in Nashik Plant stepped up 9% in the week of 28 Sep"
    named = {REWORK: "Rework hours"}
    assert refresh_evidence([a, b, REWORK], [REWORK], named) == [REWORK]
    assert refresh_evidence([REWORK, REWORK], [REWORK]) == [REWORK]


class _Model:
    def __init__(self, suggestions: list[dict[str, Any]]) -> None:
        self.got = SimpleNamespace(ok=True, output={"suggestions": suggestions})

    def complete(self, *_a: Any, **_k: Any) -> Any:
        return self.got


class _Rows(_Session):
    def __init__(self, rows: list[Any]) -> None:
        super().__init__(rows)
        self.added: list[Any] = []

    def add(self, row: Any) -> None:
        self.added.append(row)


def _events(monkeypatch: Any) -> list[dict[str, Any]]:
    from othor.briefs import drafts

    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(drafts, "record_event", lambda _s, **k: seen.append(k))
    return seen


def test_a_new_suggestion_keeps_each_fitting_reason_once(monkeypatch: Any) -> None:
    _events(monkeypatch)
    model = _Model(
        [
            {
                "name": "Margin and discounts",
                "question": "Where is margin slipping?",
                "why": [REWORK, REWORK, MARGIN, MARGIN],
                "headline": ["gross_margin", "discount_rate"],
            }
        ]
    )
    s = _Rows([])
    (row,) = suggest(s, model, uuid.uuid4(), SPEC, "", [REWORK, MARGIN], [], about=ABOUT)  # type: ignore[arg-type]
    # the rework finding is not about margin or discounts (its number is in another family)
    assert row.evidence == [MARGIN]


def test_no_suggestion_named_as_a_brief_or_another_suggestion(monkeypatch: Any) -> None:
    _events(monkeypatch)
    model = _Model(
        [
            {"name": "Plant quality", "question": "Which plant slips?", "why": [], "headline": []},
            {"name": "Plant Quality", "question": "Where is rework up?", "why": [], "headline": []},
            {"name": "Cash", "question": "Is cash short?", "why": [], "headline": []},
            {"name": "Cash", "question": "When is cash short?", "why": [], "headline": []},
        ]
    )
    s = _Rows([])
    out = suggest(
        s,
        model,  # type: ignore[arg-type]
        uuid.uuid4(),
        SPEC,
        "",
        [],
        ["How is plant quality?"],
        existing_names=["Plant quality"],
    )
    assert [r.name for r in out] == ["Cash"]


def test_a_shown_suggestion_that_repeats_a_name_is_dropped(monkeypatch: Any) -> None:
    """Suggestions already shown on the demo: the second "Plant quality" and the one named as an
    existing brief leave the list at the next night, with an event; the rest are refreshed."""
    seen = _events(monkeypatch)
    rows = [
        SimpleNamespace(
            id=uuid.uuid4(),
            name="Plant quality",
            question="q1",
            status="shown",
            evidence=[],
            draft={"headline": []},
        ),
        SimpleNamespace(
            id=uuid.uuid4(),
            name="Margin and discounts",
            question="q2",
            status="shown",
            evidence=[REWORK, REWORK, REWORK],
            draft={"headline": ["gross_margin", "discount_rate"]},
        ),
        SimpleNamespace(
            id=uuid.uuid4(),
            name="plant quality",
            question="q3",
            status="shown",
            evidence=[],
            draft={"headline": []},
        ),
    ]
    model = _Model([])
    out = suggest(
        _Rows(rows),
        model,  # type: ignore[arg-type]
        uuid.uuid4(),
        SPEC,
        "",
        [REWORK],
        [],
        about=ABOUT,
        existing_names=["Plant Quality"],
    )
    assert [r.question for r in out] == ["q2"]
    assert rows[1].evidence == []  # off-topic, and three times
    assert [r.status for r in rows] == ["dropped", "shown", "dropped"]
    assert [e["action"] for e in seen] == ["suggested_brief.dropped"] * 2
