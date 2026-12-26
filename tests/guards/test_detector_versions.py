# SPDX-License-Identifier: Apache-2.0
"""A detector past version 1 is kept in `sweep.VERSIONED`, so tonight's run seals its version and
an earlier night replays with the one it was made with. Concentration 2 shipped in 0.61.9 without
it: every earlier night with a concentration result then failed its replay (25 Dec 2026)."""

from __future__ import annotations

from othor.engine import sweep
from othor.engine.detectors import REGISTRY
from othor.engine.replay import made_with


def test_every_detector_past_version_1_is_sealed() -> None:
    late = {n for n, d in REGISTRY.items() if d.version != "1"} - set(sweep.versioned())
    assert not late, f"add to sweep.VERSIONED and FIRST_KEPT: {sorted(late)}"


def test_a_night_that_names_no_concentration_version_ran_its_first() -> None:
    # how every night up to 0.61.8 sealed its context
    assert (
        sweep.sealed_versions({"detector_versions": {"changepoint": "10"}})["concentration"] == "1"
    )
    assert sweep.current_versions()["concentration"] == "2"


def test_a_night_made_by_2_before_it_was_sealed_replays_with_2() -> None:
    # 0.61.9 and 0.61.10: made by version 2, their context doesn't say so, their results do
    stored = [{"detector": "concentration", "version": "2"}]
    got = made_with({"detector_versions": {"changepoint": "10"}}, stored)
    assert got == {"changepoint": "10", "concentration": "2"}
    assert made_with({"detector_versions": {"concentration": "1"}}, stored)["concentration"] == "1"


def test_cross_source_seals_version_two_and_replays_version_one():
    assert sweep.current_versions()["cross_source"] == "2"
    assert sweep.sealed_versions({"detector_versions": {}})["cross_source"] == "1"
    sealed = sweep.sealed_versions({"detector_versions": {"cross_source": "2"}})
    assert sealed["cross_source"] == "2"
