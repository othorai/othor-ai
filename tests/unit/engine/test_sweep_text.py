# SPDX-License-Identifier: Apache-2.0
"""Sweep's words (M6b): every number in a card's text comes from the finding (non-negotiable 1),
the texts read like boards 5a–5c and 10p, and the same finding gives the same text."""

from __future__ import annotations

import datetime as dt
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pytest

from othor.core import fmt
from othor.engine import sweep_text

FIX = json.loads((Path(__file__).parent / "fixtures" / "findings_1nov.json").read_text())
SPEC = FIX["spec"]
BY = {(f["detector"], f["breakdown_value"]): f for f in FIX["findings"]}
NUM = re.compile(r"\d+(?:[.,]\d+)*")
# "the last 12 months", "Last 12 m": the window's definition, not a value; "the middle 80%"
# (figure style 21): the range's definition, as its chart labels it
DEFINITIONAL = {"12", "80"}


def _values(o: Any) -> list[Any]:
    if isinstance(o, dict):
        return [v for x in o.values() for v in _values(x)]
    if isinstance(o, list):
        return [v for x in o for v in _values(x)]
    return [o]


def _forms(f: dict[str, Any]) -> set[str]:
    """Every way the formatters can write a value of the finding."""
    out: set[str] = set()
    for v in _values(f):
        if isinstance(v, bool) or v is None:
            continue
        s = str(v)
        try:
            day = dt.date.fromisoformat(s[:10])
            out.add(str(day.day))
            continue
        except ValueError:
            pass
        try:
            d = Decimal(s)
        except InvalidOperation:
            out |= set(NUM.findall(s))
            continue
        for x in (d, abs(d)):
            out.add(fmt.num(x))
            for k in (1, 2):
                out.add(fmt.num(x, decimals=k))
            out.add(fmt.pct(x).rstrip("%"))
            out.add(fmt.pct(x, decimals=1).rstrip("%"))
            out.add(str(round(x)))
            out |= set(NUM.findall(sweep_text.money(x)))
            out |= set(NUM.findall(sweep_text._cr(x)))  # a column in one unit (money_col)
            out |= set(NUM.findall(sweep_text.money(x / 12)))
            # figure style 12 (0.52): a group's member in the group's unit ("−₹1.40 Cr")
            for unit in ("cr", "l"):
                for k in (0, 1, 2):
                    out |= set(NUM.findall(fmt.inr(x, unit=unit, decimals=k)))
    return {n.replace(",", "") for n in out}


def _texts(w: dict[str, Any]) -> list[str]:
    out = [w["title"], w["line"], w["consequence"], w["why_unseen"], w["money"]]
    if w.get("question"):
        out.append(w["question"]["text"])
    out += [r["text"] for r in w["reasons"]] + [r["settle"] for r in w["reasons"]]
    out += [v for _, v in w["measured"]] + w["settle"]
    if w.get("rows"):
        out += [c for row in w["rows"]["rows"] for c in row]
    return [t for t in out if t]


@pytest.mark.parametrize("key", sorted(BY, key=str))
def test_every_number_in_the_text_comes_from_the_finding(key):
    f = BY[key]
    w = sweep_text.words(f, SPEC)
    allowed = _forms(f) | DEFINITIONAL
    for text in _texts(w):
        for n in NUM.findall(text):
            assert n.replace(",", "") in allowed, (key, n, text)


def test_the_texts_read_like_the_boards():
    group = sweep_text.words(BY[("missing_records", None)], SPEC)
    assert group["title"] == "14 customers still marked active haven’t invoiced in 90+ days"
    assert group["money"] == "₹3.6 Cr"
    # text version 2 (fixes 0.42.1): no source key in the words; the page names the source
    assert group["why_unseen"].startswith("Your data has no churn status.")
    with sweep_text.source_names({"erp_db": "Invoices and customers"}):
        named = sweep_text.words(BY[("missing_records", None)], SPEC)["why_unseen"]
    assert named.startswith("Invoices and customers has no churn status.")
    from othor.briefs.values import figure_style

    with figure_style("3"):  # a run sealed before writes its own words (rule 2)
        old = sweep_text.words(BY[("missing_records", None)], SPEC)
    assert old["why_unseen"].startswith("erp_db has no churn status.")
    assert old["consequence"] == "₹3.6 Cr a year outside view"
    assert group["consequence"] == ""  # the card's money is the 12 months' total
    assert group["question"]["to"] and group["question"]["to"][0]["name"] == "Priya Menon"
    assert group["rows"]["total"] == 14 and group["rows"]["rows"][0][0] == "Shree Varada Textiles"
    cross = sweep_text.words(BY[("cross_source", None)], SPEC)
    assert cross["title"] == (
        "37 orders in sales_dw have no matching invoice in erp_db after 30 days"
    )
    assert cross["question"]["text"] == "Which system is right about these 37 orders?"
    assert len(cross["reasons"]) == 3
    nd = sweep_text.words(BY[("missing_records", "Ravira Exports")], SPEC)
    assert nd["title"] == "Ravira Exports stopped invoicing on 9 Oct"
    moved = [r for r in nd["reasons"] if r["text"].startswith("Billing moved")]
    assert moved and moved[0]["ruled_out"] and "GSTIN" in moved[0]["settle"]
    nhg = sweep_text.words(BY[("net_hiding_gross", None)], SPEC)
    assert nhg["title"] == "South fell ₹1.4 Cr; West’s rise hid it"
    pair = sweep_text.words(BY[("broken_relationship", None)], SPEC)
    # 0.42 (owner, 27 Nov 2026): the year its rank uses beside the month
    assert re.fullmatch(r"₹[\d.]+ (L|Cr) / month · ₹[\d.]+ (L|Cr) a year", pair["money"]), pair
    rv = sweep_text.words(BY[("rising_variance", "Coimbatore")], SPEC)
    assert rv["money"].endswith(" at risk") and "Coimbatore" in rv["title"]


def test_a_step_says_since_when_it_held():
    """0.33.1: a changepoint card's note read "It has held since" with no date."""
    steps = [f for f in FIX["findings"] if f["detector"] == "changepoint"]
    assert steps
    for f in steps:
        c = sweep_text.words(f, SPEC)["consequence"]
        assert re.fullmatch(r"it has held since the week of \d{1,2} \w{3}", c), c


def test_the_same_finding_gives_the_same_text():
    for f in FIX["findings"]:
        assert sweep_text.words(f, SPEC) == sweep_text.words(json.loads(json.dumps(f)), SPEC)


def _with_words(f: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The 1 Nov missing-records finding, its entity named the way an insurer would (an insurance
    pilot, 24 Nov 2026): partner banks that issue policies, not customers that invoice."""
    import copy

    spec = copy.deepcopy(SPEC)
    key = f["family"].split(":", 1)[1]
    spec.setdefault("probes", {}).setdefault("entities", {}).setdefault(key, {})["words"] = {
        "noun": "partner bank",
        "plural": "partner banks",
        "did": "issued a policy",
        "doing": "issuing policies",
        "event": "policy",
    }
    return f, spec


def test_an_entity_can_carry_its_own_words():
    f, spec = _with_words(BY[("missing_records", None)])
    group = sweep_text.words(f, spec)
    assert group["title"] == (
        "14 partner banks still marked active haven’t issued a policy in 90+ days"
    )
    assert "invoice" not in group["why_unseen"].lower() and "ordering" not in group["why_unseen"]
    assert group["rows"]["headers"][:2] == ["Partner bank", "Last policy"]
    assert group["rows"]["noun"] == "partner banks"
    one, spec = _with_words(BY[("missing_records", "Ravira Exports")])
    nd = sweep_text.words(one, spec)
    assert nd["title"] == "Ravira Exports stopped issuing policies on 9 Oct"
    # without words: today's wording, unchanged
    assert sweep_text.words(BY[("missing_records", None)], SPEC)["title"] == (
        "14 customers still marked active haven’t invoiced in 90+ days"
    )


def test_two_values_that_round_alike_get_one_more_decimal() -> None:
    """Owner, 27 Nov 2026: never "From 4.1 days to 4.1 days"; one more decimal when two
    different values would read the same, everywhere the words put two side by side."""
    st = sweep_text
    f = {"slots": {"unit": "days"}}
    assert st._units(f, "4.14", "4.08") == ("4.14 days", "4.08 days")
    assert st._units(f, "4.4", "6.1") == ("4.4 days", "6.1 days")
    assert st._units(f, "4.1", "4.10") == ("4.1 days", "4.1 days")  # the same value
    step = {
        "detector": "changepoint",
        "metric": "dispatch_time",
        "slots": {
            "unit": "days",
            "before": "4.137",
            "after": "4.081",
            "weeks_held": 4,
            "change_week": "2026-09-07",
        },
    }
    assert st._step(step, {"metrics": {}})["line"].startswith(
        "From 4.14 days to 4.08 days, held for 4 weeks."
    )


def test_a_money_per_month_says_its_year_and_a_run_sealed_before_reads_as_it_did() -> None:
    """Owner, 27 Nov 2026: where a finding's money is shown per month, the yearly figure the rank
    uses is beside it; figure style 2 and before (a run sealed before 0.42) keep the old words,
    as does the extra decimal for two values that round alike."""
    from othor.briefs.values import figure_style

    f = {
        "detector": "broken_relationship",
        "money": "1800000",
        "slots": {"money_per_month": "150000"},
    }
    assert sweep_text.money_tag(f) == "₹1.5 L / month · ₹18 L a year"
    with figure_style("2"):
        assert sweep_text.money_tag(f) == "₹1.5 L / month"
        assert sweep_text._units({"slots": {"unit": "days"}}, "4.14", "4.08") == (
            "4.1 days",
            "4.1 days",
        )


def test_a_spread_in_a_share_gives_the_middle_80_not_the_slowest_tenth() -> None:
    """0.45.1 (ABG demo): a first-pass QC rate read "the slowest tenth still take about 100.0%"."""
    f = {**BY[("rising_variance", "Coimbatore")]}
    f["slots"] = {
        **f["slots"],
        "unit": "percent",
        "p10_recent": "0.71",
        "p10_prior": "0.86",
        "p90_recent": "1.0",
        "p90_prior": "1.0",
    }
    line = sweep_text.words(f, SPEC)["line"]
    assert "slowest" not in line
    # figure style 11 (#294): no '.0'
    assert line == "The middle 80% now runs from 71% to 100%, against 86% to 100% before."


def test_a_few_carry_most_of_it_says_the_breakdowns_own_word():
    """#302 (quality check 5 Dec 2026, a made-up insurer): "Four customers now hold 61% of the
    claims paid" for four branches. From figure style 16 the concentration finding names its
    breakdown's entity in that entity's own words (title, why, question and its chart); a
    breakdown without words still says customers, and a run sealed before reads as it did."""
    import copy

    from othor.briefs import values
    from othor.engine import finding_charts

    f = BY[("concentration", None)]
    spec = copy.deepcopy(SPEC)
    spec["probes"]["entities"][f["breakdown"]]["words"] = {"noun": "branch", "plural": "branches"}
    w = sweep_text.words(f, spec)
    assert w["title"].startswith("Four branches now hold 58% of the ")
    assert "customer" not in w["title"] + w["why_unseen"] + w["question"]["text"]
    assert "branches" in w["why_unseen"] and "four branches hold" in w["question"]["text"]
    chart = finding_charts._concentration(f, None, spec)  # type: ignore[arg-type]
    assert chart.title.startswith("Top 4 branches' share") and "customer" not in chart.alt_text
    # without words: as before
    assert sweep_text.words(f, SPEC)["title"].startswith("Four customers now hold")
    assert finding_charts._concentration(f, None, SPEC).title.startswith("Top 4 customers'")  # type: ignore[arg-type]
    # a run sealed in figure style 15 keeps its words
    with values.figure_style("15"):
        assert sweep_text.words(f, spec)["title"].startswith("Four customers now hold")
        assert finding_charts._concentration(f, None, spec).title.startswith("Top 4 customers'")  # type: ignore[arg-type]


def _premiums() -> dict[str, Any]:
    """#302 part 2: a made-up insurer's keys cross-check between two tables of one source."""
    import copy

    f = copy.deepcopy(BY[("cross_source", None)])
    f["metric"] = "premium_policy"
    f["slots"].update(
        {
            "count": 107,
            "checked": 107,
            "lag_days": 7,
            "noun": "first premiums",
            "left": "first_premiums in core_db",
            "left_source": "core_db",
            "right": "policies in core_db",
            "right_source": "core_db",
            "right_table": "policies",
        }
    )
    return f


def test_a_cross_check_in_one_source_names_each_side_once():
    """#302 part 2 (owner, 8 Dec 2026): "107 first premiums in first premiums have no matching
    policy in policies after 7 days" read the table name twice. From figure style 16, two tables
    of one source: "107 first premiums have no matching policy after 7 days"; two sources keep
    their names; a run sealed before reads as it did."""
    from othor.briefs import values

    f, spec = _premiums(), {**SPEC, "probes": {**SPEC["probes"], "reconcile": []}}
    w = sweep_text.words(f, spec)
    assert w["title"] == "107 first premiums have no matching policy after 7 days"
    assert " in first premiums" not in w["line"] and " in policies" not in w["line"]
    # two sources: as before
    two = sweep_text.words(BY[("cross_source", None)], SPEC)
    assert (
        two["title"].startswith("37 orders in ") and " have no matching invoice in " in two["title"]
    )
    with values.figure_style("15"):
        old = sweep_text.words(f, spec)
    assert old["title"].startswith("107 first premiums in first premiums have no matching")


def test_not_a_revenue_figure_only_for_sales_amounts():
    """#302 (owner, 8 Dec 2026): the mismatch line says "not a revenue figure" only when what it
    compares is a sales amount (orders, invoices, sales, revenue, billing, dispatches); premiums
    and claims never read it. A run sealed before keeps it."""
    from othor.briefs import values

    spec = {**SPEC, "probes": {**SPEC["probes"], "reconcile": []}}
    w = sweep_text.words(_premiums(), spec)
    assert "revenue" not in w["line"] and w["line"].endswith(
        "This is a mismatch between two systems."
    )
    sales = sweep_text.words(BY[("cross_source", None)], SPEC)
    assert sales["line"].endswith("This is a mismatch between two systems, not a revenue figure.")
    with values.figure_style("15"):
        assert "not a revenue figure" in sweep_text.words(_premiums(), spec)["line"]


def test_a_few_carry_most_of_it_says_its_consequence_in_general_words():
    """#302 (owner, 8 Dec 2026): a breakdown with its own words isn't an order book: "most of this
    number rests on these four"; customers keep the order book's words."""
    import copy

    from othor.briefs import values

    f = BY[("concentration", None)]
    spec = copy.deepcopy(SPEC)
    spec["probes"]["entities"][f["breakdown"]]["words"] = {"noun": "branch", "plural": "branches"}
    assert sweep_text.words(f, spec)["consequence"] == "most of this number rests on these four"
    assert sweep_text.words(f, SPEC)["consequence"] == "the order book's next invoices"
    with values.figure_style("15"):
        assert sweep_text.words(f, spec)["consequence"] == "the order book's next invoices"


def test_a_sentence_that_opens_with_a_source_name_starts_with_a_capital():
    """100-night run, 8 Dec 2026: "the ERP has no churn status." on 86 of 101 nights; the
    spoken name ("the ERP", "the larkmoor database") opens the sentence with a capital, its own
    casing otherwise kept. Nights made before (figure style 15) keep their words."""
    from othor.briefs.values import figure_style

    f = BY[("missing_records", None)]
    for name, want in (
        ("the ERP", "The ERP has no churn status."),
        ("the larkmoor database", "The larkmoor database has no churn status."),
        ("iERP", "iERP has no churn status."),
    ):
        with sweep_text.source_names({"erp_db": name}):
            assert sweep_text.words(f, SPEC)["why_unseen"].startswith(want), name
    with figure_style("15"), sweep_text.source_names({"erp_db": "the ERP"}):
        assert sweep_text.words(f, SPEC)["why_unseen"].startswith("the ERP has no churn status.")
