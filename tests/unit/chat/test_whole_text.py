# SPDX-License-Identifier: Apache-2.0
"""Whole replies (M43.2, #208) and honest draft words (0.43 section 6a)."""

from __future__ import annotations

from othor.chat import text as t


def test_whole_keeps_short_text() -> None:
    got = t.whole(" Net revenue fell.\n\nIt was South. ", 300)
    assert got == "Net revenue fell.\n\nIt was South."


def test_whole_cuts_at_the_last_full_sentence() -> None:
    long = (
        "I can't rebuild it from customers alone. The invoices tab has invoice_date. To change "
        "how it is calculated, redefine it from the invoices tab and its invoice_date column."
    )
    got = t.whole(long, 90)
    assert got == "I can't rebuild it from customers alone. The invoices tab has invoice_date."
    assert not got.endswith("invoi")


def test_whole_without_a_sentence_end_never_cuts_a_word() -> None:
    got = t.whole("from the invoices tab and its invoice_date column and more words", 30)
    assert got.endswith("…") and "invoic…" not in got
    assert got == "from the invoices tab and its…"


def test_draft_reply_never_claims_it_happened() -> None:
    said = "Got it — your goal is now ₹60 Cr for the year. Apply it below."
    assert t.drop_claims(said) == "Apply it below."
    assert t.drop_claims("I've saved your definition. Here it is.") == "Here it is."
    assert t.drop_claims("Here is the goal I'd add.") == "Here is the goal I'd add."


def test_admin_is_never_told_to_ask_an_admin() -> None:
    said = "The number can't be rebuilt here. To change it, ask your Othor admin to redefine it."
    assert t.drop_ask_admin(said, admin=True) == "The number can't be rebuilt here."
    assert t.drop_ask_admin(said, admin=False) == said
    assert t.who_can_apply("admin") == ""
    assert "admin" in t.who_can_apply("member")


def test_the_lead_never_ends_with_two_full_stops() -> None:
    """0.43.1 (eval 22): the owner's line already ended with a full stop; the lead adds none."""
    it = {"text": "Add · Numbers", "before": "", "after": "New customers moves with net revenue."}
    assert t.draft_lead([it]) == "I'd add this: New customers moves with net revenue."
    assert t.draft_lead([{**it, "after": "Is it right?"}]) == "I'd add this: Is it right?"
    plain = {**it, "after": "New customers moves with net revenue"}
    assert t.draft_lead([plain]) == "I'd add this: New customers moves with net revenue."
    gone = {"text": "Remove · Goal", "before": "Net revenue goal.", "after": ""}
    assert t.draft_lead([gone]) == "I'd remove this: Net revenue goal."
    both = {"text": "Change · Goal", "before": "A.", "after": "B."}
    assert t.draft_lead([both]) == "I'd change A to B."
