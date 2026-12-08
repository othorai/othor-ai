# SPDX-License-Identifier: Apache-2.0
"""#253 (indigodemo, 3 Dec 2026): a cross-check of two figures in one source read "erp_db_demo
(MySQL) and erp_db_demo (MySQL) differ by ₹22.1 L…": both sides named the same source, so the
plain-sides test (text version 4) fell back to the raw labels. Text version 5 names what each side
is, then where ("Collections and bank credits in ERP differ by …"); a run sealed before replays
with its own words (figure style 8, rule 2). The Home question asks by the same names."""

from __future__ import annotations

from othor.briefs import shown_issue
from othor.briefs.values import FIGURE_STYLE, figure_style
from othor.core import fmt
from othor.engine import sweep_text
from othor.engine.asks import ask

SPEC = {
    "metrics": {
        "collected": {"name": "Collections", "source_label": "erp_db_demo (MySQL)"},
        "bank_credits": {"name": "Bank credits", "source_label": "erp_db_demo (MySQL)"},
    },
    "probes": {
        "reconcile": [
            {
                "key": "bank_matches_collections",
                "kind": "periods",
                "a": "collected",
                "b": "bank_credits",
                "a_label": "erp_db_demo (MySQL)",
                "b_label": "erp_db_demo (MySQL)",
            }
        ]
    },
}
F = {
    "fingerprint": "x1",
    "detector": "cross_source",
    "metric": "bank_matches_collections",
    "family": "reconcile:bank_matches_collections",
    "money": "2210000",
    "state": "needs_confirmation",
    "status": "open",
    "slots": {
        "a": "erp_db_demo (MySQL)",
        "b": "erp_db_demo (MySQL)",
        "grain": "month",
        "period": "2026-10-01",
    },
}
RAW = "erp_db_demo (MySQL) and erp_db_demo (MySQL) differ by"


def _words(style: str | None = None, names: dict[str, str] | None = None) -> dict:
    with fmt.money_style("INR"), figure_style(style), sweep_text.source_names(names or {}):
        return sweep_text.words(F, SPEC)


def test_two_figures_of_one_source_are_named_by_what_each_is():
    w = _words()
    assert w["title"] == (
        "Collections and bank credits in your MySQL database differ by ₹22.1 L for the last "
        "complete month (October)"
    )
    assert w["version"] == sweep_text.SIDES_VERSION == "5"
    said = " ".join(
        [w["title"], w["line"], w["question"]["text"], *(r["text"] for r in w["reasons"])]
    )
    assert "erp_db" not in said and "(MySQL)" not in said


def test_the_page_names_the_source_as_data_sources_does():
    w = _words(names={"erp_db_demo": "ERP"})
    assert w["title"].startswith("Collections and bank credits in ERP differ by ₹22.1 L")


def test_a_run_sealed_before_replays_with_its_own_words():
    assert int(FIGURE_STYLE) >= 8
    for style in ("1", "6", "7"):
        w = _words(style)
        assert w["title"].startswith(RAW), style
        assert w["version"] != sweep_text.SIDES_VERSION
    with sweep_text.named_sides(False):
        assert sweep_text.words(F, SPEC)["title"].startswith(RAW)


def test_the_page_shows_a_run_sealed_before_in_plain_words_without_changing_it():
    stored = {**F, "text": _words("7")}
    shown = shown_issue.upgrade(stored, SPEC, "7", {"erp_db_demo": "ERP"})
    assert shown["text"]["title"].startswith("Collections and bank credits in ERP differ by")
    assert stored["text"]["title"].startswith(RAW)  # nothing stored changes


def test_two_sources_keep_version_4_words():
    two = {**F, "slots": {**F["slots"], "b": "Google Sheets · MIS-Weekly"}}
    with fmt.money_style("INR"):
        w = sweep_text.words(two, SPEC)
    assert w["title"].startswith("Your MySQL database and the MIS-Weekly sheet differ by")
    assert w["version"] == sweep_text.PLAIN_VERSION


def test_two_databases_of_one_kind_are_never_one_source():
    two = {**F, "slots": {**F["slots"], "b": "sales_dw (MySQL)"}}
    with fmt.money_style("INR"):
        w = sweep_text.words(two, SPEC)
        q = ask(SPEC, two)
    assert w["title"].startswith("Collections and bank credits differ by ₹22.1 L")
    with fmt.money_style("INR"), sweep_text.source_names({"sales_dw": "Sales warehouse"}):
        assert sweep_text.words(two, SPEC)["title"].startswith(
            "Your MySQL database and Sales warehouse differ by"
        )
    assert q is not None and "same_source" not in q["subject"]  # a source can be the book


def test_without_the_checks_numbers_it_still_never_repeats_the_label():
    with fmt.money_style("INR"):
        w = sweep_text.words(F, {"metrics": {}})
    assert w["title"].startswith("Two figures in your MySQL database differ by ₹22.1 L")


def test_the_home_question_asks_by_the_numbers_names():
    with fmt.money_style("INR"):
        q = ask(SPEC, F)
    assert q is not None
    assert q["text"] == "Which figure is right: Collections or bank credits?"
    assert q["quick_replies"][:2] == ["Collections is right", "Bank credits is right"]
    assert q["subject"]["sides"] == ["Collections", "Bank credits"]
    assert q["subject"]["same_source"] is True  # no source to make the book of record
