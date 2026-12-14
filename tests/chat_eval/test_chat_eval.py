# SPDX-License-Identifier: Apache-2.0
"""The Chat 2.0 eval in CI (plan section 7, layer a): every case with a cassette runs on its
recorded model outputs (no live model, no tokens) and must pass every check that applies. The
tester's cases (the six from the issues, the nine from her screenshots) start recorded; the rest
are recorded at the first live run (scripts/chat_eval.py --live)."""

from __future__ import annotations

import pytest

from tests.chat_eval import scorer

DOC = scorer.cases()
RECORDED = [c for c in DOC["cases"] if c.get("cassette")]


def test_the_set_is_the_61_for_0_43() -> None:
    ids = [c["id"] for c in DOC["cases"]]
    assert len(ids) == 61 and len(set(ids)) == 61
    assert set(ids) == set(range(1, 53)) | set(range(68, 77))
    tester = [c for c in DOC["cases"] if c.get("tester")]
    assert {68, 69, 70, 71, 72, 73, 74, 75, 76} <= {c["id"] for c in tester}
    assert all(c.get("cassette") for c in tester if c["id"] >= 68)  # her nine are recorded


@pytest.mark.parametrize("case", RECORDED, ids=[f"q{c['id']}" for c in RECORDED])
def test_recorded_case_passes(case, staples) -> None:  # type: ignore[no-untyped-def]
    cas = scorer.cassette(case["cassette"])
    with staples.session() as s:
        company = staples.company(s)
        got = scorer.run(case, cas, s, company)
        checks = scorer.score(case, cas, got, s, company, DOC["must_not_any"])
    failed = sorted(k for k, ok in checks.items() if not ok)
    assert not failed, (
        f"q{case['id']}: {failed}\nreply: {got['message'].text if got['message'] else None}"
    )
