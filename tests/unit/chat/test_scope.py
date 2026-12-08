# SPDX-License-Identifier: Apache-2.0
"""0.43.3 (owner, 1 Dec 2026): the side panel decides by code what a question is about: this
page (it names something the page shows, or points at it), another page (it names a page or
something that lives there: answered from it, linked "From <page> →"), or general (the whole of
last night, the page ignored). No checkbox, no model. The items are the sample's 1 Nov night as
its pages show them (tests/web/test_chat_scope_0433.py reads them from the night itself)."""

from __future__ import annotations

import pytest

from othor.chat import scope as S

SWEEP = (
    "14 customers still marked active haven’t invoiced in 90+ days",
    "37 orders in sales_dw have no matching invoice in erp_db after 30 days",
    "South fell ₹1.4 Cr; West’s rise hid it",
    "Dispatch time spread at Coimbatore tripled from 14 Sep while the average held at 4.3 days",
    "Four customers now hold 58% of the order book",
    "Ravira Exports stopped invoicing on 9 Oct",
    "Receivables over 60 days stepped up in the week of 10 Aug",
    "Freight expense tracked metres dispatched for 128 weeks, then decoupled on 14 Sep",
)
HOME = (
    "Net revenue FY27 target ₹60 Cr → tracking ₹57.2 Cr",
    "Invoiced line value gives the same numbers as Invoiced value. Keep one?",
    "Add “Gross margin %”",
)
GOALS = (
    "DSO under 45 days by 31 Mar",
    "₹60 Cr net revenue in FY27, by 31 Mar",
    "Gross margin per metre above ₹42",
)
PAGES = [
    S.Page("/home", "Home", HOME, S._words("/home", "Home"), S.SECTIONS["/home"]),
    S.Page("/brief", "Morning Brief", ("Leadership", "Leadership brief"), S._words("/brief", "")),
    S.Page("/sweep", "Sweep", SWEEP, S._words("/sweep", "Sweep"), S.SECTIONS["/sweep"]),
    S.Page("/ontology", "Business Model", GOALS, S._words("/ontology", ""), ("To review", "Goals")),
    S.Page("/settings", "Settings", (), S._words("/settings", "Settings")),
    S.Page("/forecasts", "Forecasts", (), S._words("/forecasts", "Forecasts")),
    S.Page("/look-back", "Look back", (), S._words("/look-back", "Look back")),
    S.Page("/dashboards", "Dashboards", (), S._words("/dashboards", "Dashboards")),
]
COMMON = (
    "Net revenue",
    "net",
    "revenue",
    "DSO",
    "dso",
    "Dispatch time spread",
    "dispatch",
    "time",
    "spread",
    "Receivables over 60 days",
    "receivables",
    "over",
    "days",
    "orders",
    "customers",
    "active",
    "gross",
    "margin",
    "metre",
    "freight",
    "expense",
    "order",
    "book",
)


def cls(q: str, path: str) -> S.Scope:
    return S.classify(q, path, PAGES, COMMON)


# --- (a) this page -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "item"),
    [
        ("Why did South fall?", SWEEP[2]),  # a name in a finding's title
        ("What is the ₹1.4 crore about?", SWEEP[2]),  # one of its figures, written out
        ("Who are the 14 customers?", SWEEP[0]),
        ("Which four customers hold 58%?", SWEEP[4]),
        ("When did Ravira stop?", SWEEP[5]),
        ("What does Which checks ran mean?", "Which checks ran"),  # a heading
    ],
)
def test_a_question_naming_what_sweep_shows_is_about_sweep(question: str, item: str) -> None:
    got = cls(question, "/sweep")
    assert (got.kind, got.page, got.item) == ("here", "Sweep", item)
    assert got.note.startswith("Asked on Sweep") and got.link() is None
    assert got.tool == "findings"


def test_a_finding_page_is_sweep() -> None:
    got = cls("Is Coimbatore getting worse?", "/sweep/finding/abc123")
    assert (got.kind, got.page, got.item) == ("here", "Sweep", SWEEP[3])


@pytest.mark.parametrize(
    ("question", "path", "page"),
    [
        ("What does this mean?", "/sweep", "Sweep"),
        ("Explain the second one on this page", "/ontology", "Business Model"),
        ("Is this finding a one-off?", "/sweep", "Sweep"),
        ("What should I do here?", "/home", "Home"),
        ("Who is on the Leadership brief?", "/brief", "Morning Brief"),  # its own page's name
        ("Are we on track for DSO under 45 days?", "/ontology", "Business Model"),  # a goal
        ("What's in Questions for you?", "/home", "Home"),
    ],
)
def test_this_and_here_point_at_the_page(question: str, path: str, page: str) -> None:
    got = cls(question, path)
    assert (got.kind, got.page) == ("here", page)


# --- (b) another page ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "path", "page", "url"),
    [
        ("What does the forecast say for December?", "/home", "Forecasts", "/forecasts"),
        ("What did Sweep find last night?", "/ontology", "Sweep", "/sweep"),
        ("Is this finding a one-off?", "/home", "Sweep", "/sweep"),
        ("What did Look back say about FY26?", "/sweep", "Look back", "/look-back"),
        ("Anything new in Dashboards?", "/brief", "Dashboards", "/dashboards"),
        ("What's in my Business Model?", "/sweep", "Business Model", "/ontology"),
        ("What does the Leadership brief say?", "/sweep", "Morning Brief", "/brief"),
        ("Why did Ravira Exports stop invoicing?", "/home", "Sweep", "/sweep"),  # its title
        ("Who are the 14 customers that haven't invoiced?", "/brief", "Sweep", "/sweep"),
    ],
)
def test_a_page_or_its_item_named_elsewhere_is_that_page(
    question: str, path: str, page: str, url: str
) -> None:
    got = cls(question, path)
    assert (got.kind, got.page) == ("other", page)
    assert got.link() == {"text": f"From {page}", "url": url}
    assert got.note.startswith(f"About {page}")


def test_another_page_reads_its_own_stored_results() -> None:
    assert cls("What did Sweep find?", "/home").tool == "findings"
    assert cls("Show me the forecast", "/home").tool == "whats_ahead"
    assert cls("What does the Leadership brief say?", "/sweep").tool == "brief"
    assert cls("Anything in Discover?", "/home").tool == ""  # the model reads it; still linked


# --- (c) general ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "Why did net revenue fall in October?",  # a number's name is on every page
        "How is cash?",
        "Which customers paid late?",
        "What are receivables over 60 days?",  # a number's name and its figure
        "Brief me on the month",  # "brief me" is not the Morning Brief
        "Give me a summary of October",  # "summary" names no page (Summary retired 3 Dec 2026)
    ],
)
@pytest.mark.parametrize("path", ["/home", "/sweep", "/ontology", "/brief", "/settings", ""])
def test_a_question_naming_nothing_on_a_page_is_general(question: str, path: str) -> None:
    got = cls(question, path)
    assert got.kind == "general" and got.note == "" and got.link() is None and got.tool == ""


def test_unknown_or_no_page_is_general() -> None:
    assert cls("What does this mean?", "/nowhere").kind == "general"
    assert cls("What does this mean?", "").kind == "general"
