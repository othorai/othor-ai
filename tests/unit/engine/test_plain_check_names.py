# SPDX-License-Identifier: Apache-2.0
"""0.47.1 (ABG demo, rule 10): brief cards, Sweep and the finding's chip read "RISING VARIANCE"
and "CHANGEPOINT". A check is shown by its plain name; the run stores its label as it always has,
so a replay stays byte for byte."""

from __future__ import annotations

from othor.engine import sweep_text


def test_a_check_is_shown_by_its_plain_name() -> None:
    assert sweep_text.name_of("changepoint") == "Step change"
    assert sweep_text.name_of("rising_variance") == "Widening spread"
    # 0.48 (owner, 4 Dec 2026)
    assert sweep_text.name_of("forecast_breach") == "Outside its forecast"
    assert sweep_text.name_of("broken_relationship") == "Stopped moving together"
    assert sweep_text.name_of("cross_source") == "Two sources disagree"
    assert sweep_text.name_of("missing_records") == "Records went missing"
    assert sweep_text.name_of("concentration") == "A few carry most of it"
    assert sweep_text.name_of("net_hiding_gross") == "One part hid another"
    assert sweep_text.name_of("bimodal_average") == "Two groups, one average"
    assert sweep_text.name_of("process_artefact") == "Looks like a data quirk"
    assert sweep_text.name_of("lead_lag") == "Moves ahead of another"
    assert sweep_text.shown_label("Changepoint") == "Step change"
    assert sweep_text.shown_label("") == ""


def test_the_stored_label_is_the_runs_own_and_swapped_as_shown() -> None:
    assert sweep_text.LABELS["changepoint"] == "Changepoint"  # what a run writes (replay)
    f = {"detector": "rising_variance", "text": {"label": "Rising variance", "title": "T"}}
    shown = sweep_text.plain_label(f)
    assert shown["text"] == {"label": "Widening spread", "title": "T"}
    assert f["text"]["label"] == "Rising variance"  # the stored finding is untouched
    same = {"detector": "outside", "text": {"label": "Outside the usual"}}
    assert sweep_text.plain_label(same) is same
