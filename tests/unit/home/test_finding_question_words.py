# SPDX-License-Identifier: Apache-2.0
"""Home questions from findings read in the business's own words (fixes 0.42.1, from an insurance
pilot's Business Model document, 27 Nov 2026): a quiet entity's question uses the entity words the
Sweep card and the brief use; "every day", never "every 1 days"; when both sides of a cross-check
are tables in the same source, the question names the two tables, never the same label twice."""

from __future__ import annotations

import copy
from typing import Any

from othor.engine import sweep_text
from othor.engine.asks import ask

QUIET: dict[str, Any] = {
    "status": "open",
    "state": "not_determinable",
    "detector": "missing_records",
    "fingerprint": "fpN",
    "family": "entity:partner_bank",
    "metric": "first_year_premium",
    "entities": ["Kaveri Bank"],
    "window": ["2026-07-28", "2026-07-31"],
    "money": "1200000.00",
    "slots": {"name": "Kaveri Bank", "gap_days": 3, "median_days": 1, "last": "2026-07-28"},
    "reasons": [
        {"text": "moved to a competitor", "ruled_out": False},
        {"text": "on hold", "ruled_out": False},
    ],
}
WORDS = {
    "noun": "partner bank",
    "plural": "partner banks",
    "did": "issued a policy",
    "doing": "issuing policies",
    "event": "policy",
}
SPEC_WORDS = {"owners": [], "probes": {"entities": {"partner_bank": {"words": WORDS}}}}


def test_a_quiet_entity_is_asked_about_in_its_own_words():
    q = ask(SPEC_WORDS, QUIET)
    assert q is not None
    assert q["why"] == (
        "No policy in 3 days, against every day before. Possible: moved to a competitor, on hold."
    )
    assert "invoice" not in q["why"]


def test_without_words_the_question_reads_as_before_with_proper_plurals():
    f = copy.deepcopy(QUIET)
    f["slots"].update(gap_days=23, median_days=7)
    q = ask({"owners": []}, f)
    assert q is not None
    assert q["why"].startswith("No invoice in 23 days, against every 7 days before.")
    f["slots"].update(gap_days=1, median_days="1.2")
    q = ask({"owners": []}, f)
    assert q is not None
    assert q["why"].startswith("No invoice in 1 day, against every day before.")


CROSS: dict[str, Any] = {
    "status": "open",
    "state": "needs_confirmation",
    "detector": "cross_source",
    "fingerprint": "fpC",
    "family": "reconcile:issued_vs_collected",
    "metric": "policies_issued",
    "money": "0",
    "slots": {
        "count": 3872,
        "lag_days": 30,
        "left": "issuance in insurer_db",
        "right": "collections in insurer_db",
        "noun": "policies",
        "left_source": "insurer_db",
        "right_source": "insurer_db",
        "right_table": "collections",
        "checked": 90000,
    },
}


def test_two_tables_in_one_source_are_named_by_table():
    q = ask({"owners": []}, CROSS)
    assert q is not None
    assert q["subject"]["sides"] == ["issuance", "collections"]
    assert q["quick_replies"] == [
        "issuance is right",
        "collections is right",
        "Not sure, look into it",
    ]
    # #302 (figure style 16): the two tables named once, in the quick replies, not the words
    assert q["why"] == "3,872 policies have no matching collection after 30 days."
    assert q["subject"]["same_source"] is True
    # the Sweep card says the same
    card = sweep_text._cross(CROSS, {})
    assert card["title"] == "3,872 policies have no matching collection after 30 days"
    assert "insurer_db" not in card["title"] + card["line"]


def test_an_open_question_takes_tonights_wording_an_answered_one_keeps_its_own(
    session_factory, two_companies
):
    """A finding's question is never asked twice, but while it waits its words follow tonight's
    (a fix to the wording reaches questions already on Home and in the document); an answered
    one keeps the words it was answered under."""
    import sqlalchemy as sa

    from othor.core.tenancy import tenant_scope
    from othor.ontology.models import Question
    from othor.ontology.questions import raise_questions

    cid, _other = two_companies
    old = {
        **ask({"owners": []}, QUIET),  # type: ignore[dict-item]
        "why": "No invoice in 3 days, against every 1 days before.",
    }
    other = {**old, "fingerprint": "finding:other"}
    with session_factory() as s, tenant_scope(cid):
        raise_questions(s, [old, other])
        done = s.scalars(sa.select(Question).where(Question.fingerprint == "finding:other")).one()
        done.status, done.answer_text = "answered", "No, look into it"
        s.commit()
    new = ask(SPEC_WORDS, QUIET)
    assert new is not None
    with session_factory() as s, tenant_scope(cid):
        made = raise_questions(s, [new, {**new, "fingerprint": "finding:other"}])
        assert made == []
        got = {q.fingerprint: q for q in s.scalars(sa.select(Question))}
        assert got["finding:fpN"].why.startswith("No policy in 3 days, against every day before")
        assert got["finding:other"].why == "No invoice in 3 days, against every 1 days before."


def test_two_sources_keep_their_source_names():
    f = copy.deepcopy(CROSS)
    f["slots"].update(
        left="dispatches in sales_dw",
        right="invoices in erp_db",
        left_source="sales_dw",
        right_source="erp_db",
        right_table="invoices",
        noun="orders",
        count=37,
    )
    q = ask({"owners": []}, f)
    assert q is not None
    assert q["subject"]["sides"] == ["sales_dw", "erp_db"]
    assert q["why"] == "37 orders in sales_dw have no matching invoice in erp_db after 30 days."
    assert "same_source" not in q["subject"]
