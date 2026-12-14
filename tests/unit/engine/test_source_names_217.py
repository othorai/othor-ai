# SPDX-License-Identifier: Apache-2.0
"""#217 (owner, 30 Nov 2026): a finding's words name a source by the owner's own name on Data
sources ("Sales database", "ERP"), never its key ("sales_dw", "erp_db"), wherever a page, an
email or the chat shows them.

A run never knows the names (they live on Data sources and change without a run): it writes the
key, as it always has, so a run sealed before or after this change replays byte for byte (rule
2). The page names the source from the stored slots (`sweep_text.source_names`), the way a
group gone quiet already does (fixes 0.42.1)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from othor.briefs import shown_issue
from othor.briefs.values import figure_style
from othor.connectors import naming
from othor.core import fmt
from othor.engine import sweep_text
from othor.engine.asks import ask

FIX = json.loads((Path(__file__).parent / "fixtures" / "findings_1nov.json").read_text())
SPEC = FIX["spec"]
CROSS = next(f for f in FIX["findings"] if f["detector"] == "cross_source")
NAMES = {"sales_dw": "Sales database", "erp_db": "ERP"}
RAW = "37 orders in sales_dw have no matching invoice in erp_db after 30 days"
NAMED = "37 orders in Sales database have no matching invoice in ERP after 30 days"


def _words(style: str | None = None, names: dict[str, str] | None = None) -> dict:
    with fmt.money_style("INR"), figure_style(style):
        if names is None:
            return sweep_text.words(CROSS, SPEC)
        with sweep_text.source_names(names):
            return sweep_text.words(CROSS, SPEC)


@pytest.mark.parametrize("style", ["1", "3", "5", "6", None])
def test_the_run_writes_the_key_as_it_always_has(style):
    """The run has no names: tonight's words and every sealed style's are the same bytes."""
    w = _words(style)
    assert w["title"] == RAW
    assert "in sales_dw with no matching invoice in erp_db" in w["line"]


def test_a_page_that_knows_the_names_shows_them_everywhere_in_the_card():
    w = _words(names=NAMES)
    assert w["title"] == NAMED
    assert "in Sales database with no matching invoice in ERP" in w["line"]
    said = " ".join(r["text"] for r in w["reasons"])
    assert "sales_dw" not in said and "erp_db" not in said
    assert "open drafts in ERP" in said and "Sales database was not updated" in said
    # a source without a name keeps its key; every number is the finding's own
    part = _words(names={"erp_db": "ERP"})
    assert part["title"] == "37 orders in sales_dw have no matching invoice in ERP after 30 days"
    assert w["question"] == _words()["question"]


def test_two_tables_in_one_source_are_still_named_by_table():
    f = copy.deepcopy(CROSS)
    f["slots"] |= {"right_source": "sales_dw", "right": "invoices in sales_dw"}
    with fmt.money_style("INR"), sweep_text.source_names(NAMES):
        w = sweep_text.words(f, SPEC)
    # #302 (figure style 16): two tables of one source named once
    assert w["title"] == "37 orders have no matching invoice after 30 days"


@pytest.mark.parametrize("style", ["3", "5", "6"])
def test_a_finding_stored_by_a_run_sealed_before_is_shown_with_the_names(style):
    """A stored finding's words are the run's own; the page shows them with the names, the
    stored finding is untouched, and without names nothing changes."""
    stored = {**CROSS, "text": _words(style)}
    before = json.dumps(stored, sort_keys=True)
    with fmt.money_style("INR"):
        shown = shown_issue.upgrade(stored, SPEC, style, NAMES)
        same = shown_issue.upgrade(stored, SPEC, style, {})
    assert shown["text"]["title"] == NAMED
    assert "Sales database" in shown["text"]["line"]
    assert "erp_db" not in json.dumps(shown["text"]["reasons"])
    # without names nothing is renamed; figure style 14 (0.53) shows an older run's money column
    # in one unit ('₹11.2 L', '₹0.08 Cr' → '₹11.2 L', '₹7.96 L'), its rows only
    assert {k: v for k, v in same["text"].items() if k != "rows"} == {
        k: v for k, v in stored["text"].items() if k != "rows"
    }
    assert {r[3][-1] for r in same["text"]["rows"]["rows"]} == {"L"}
    assert json.dumps(stored, sort_keys=True) == before


def test_a_reworded_stored_title_stays_as_stored():
    stored = {**CROSS, "text": {**_words("6"), "title": "Reworded by a later version"}}
    with fmt.money_style("INR"):
        shown = shown_issue.upgrade(stored, SPEC, "6", NAMES)
    assert shown["text"]["title"] == "Reworded by a later version"
    assert "Sales database" in shown["text"]["line"]


def test_a_brief_issue_stored_before_names_the_sources_in_its_items():
    stored_f = {**CROSS, "fingerprint": "x1", "change": "New", "text": _words("6")}
    item = {
        "fingerprint": "x1",
        "title": stored_f["text"]["title"],
        "line": stored_f["text"]["line"],
        "change": "New",
        "money": "₹1 Cr",
    }
    body = {"date": "2026-11-01", "items": [item], "quiet": True}
    with fmt.money_style("INR"):
        new = shown_issue.findings([stored_f], SPEC, "6", NAMES)
        b = shown_issue.body(body, [stored_f], new, SPEC, style="6", rules_v="8")
    assert b["items"][0]["title"] == NAMED
    assert "Sales database" in b["items"][0]["line"]
    assert body["items"][0]["title"] == RAW  # nothing stored changed


def test_a_home_question_names_the_sources_as_shown():
    """The question is stored with the keys (its replies find their side by them); what the
    owner reads names the sources, and a reply keeps its value."""
    q = ask(SPEC, {**CROSS, "status": "open", "state": "needs_confirmation"})
    assert q is not None and "in sales_dw have no matching" in q["why"]
    assert naming.shown(q["why"], NAMES) == (
        "37 orders in Sales database have no matching invoice in ERP after 30 days."
    )
    assert naming.reply_label("sales_dw is right", NAMES) == "Sales database is right"
    assert naming.reply_label("Not sure, look into it", NAMES) == "Not sure, look into it"
    assert naming.shown(q["why"], {}) == q["why"]


def test_words_othor_ai_wrote_name_the_sources_where_they_quote_a_finding():
    """A model's brief sentences quote a finding's title: the source there is named too, and
    only where it reads as a place ("in sales_dw"), never inside another word."""
    said = "Check 37 orders in sales_dw that have no invoice in erp_db; sales_dwh is another."
    assert naming.shown(said, NAMES) == (
        "Check 37 orders in Sales database that have no invoice in ERP; sales_dwh is another."
    )
    prose = {"source": "model", "model": {"title": said, "actions": [said]}, "template": {}}
    got = naming.prose(prose, NAMES)
    assert "sales_dw " not in got["model"]["title"] and "ERP" in got["model"]["actions"][0]
    assert prose["model"]["title"] == said  # stored prose untouched
    assert naming.prose(None, NAMES) is None
    assert naming.prose({"source": "template"}, NAMES) == {"source": "template"}
