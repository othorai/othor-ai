# SPDX-License-Identifier: Apache-2.0
"""Brief rules 14 (owner, 7 Dec 2026): "Since yesterday" keeps 0.51's rule and counts only what
the brief shows; the "N more in Sweep" line names the left-out findings that matter: "5 more in
Sweep · 1 worse · 1 good news", or "5 more in Sweep" when none got worse or is good news. Every
count by code; an issue made by rules 13 keeps its bytes and its old line."""

from __future__ import annotations

from othor import figures
from othor.briefs.assemble import more_tags
from othor.mail.messages import more_text


def _f(fp, change="Open", good=False, status="open"):
    return {
        "fingerprint": fp,
        "status": status,
        "change": change,
        "slots": {"good_news": True} if good else {},
    }


def test_the_left_out_findings_that_matter_are_named():
    """As a sample's 23 Nov: two Worse items and a New one in the brief; Sweep also has a
    channel-stuffing finding read as good news, a worse one and three others the brief leaves
    out."""
    shown = {"w1", "w2", "n1"}
    found = [
        _f("w1", "Worse"),
        _f("w2", "Worse"),
        _f("n1", "New"),
        _f("stuffing", "New", good=True),
        _f("w3", "Worse"),
        _f("o1"),
        _f("o2"),
        _f("o3", "Better"),
        _f("gone", "Worse", status="resolved"),
    ]
    tags = more_tags(found, shown)
    assert tags == {"worse": 1, "good news": 1}
    assert figures.more_line(5, tags) == "5 more in Sweep · 1 worse · 1 good news"
    assert figures.more_line(5, {"worse": 0, "good news": 0}) == "5 more in Sweep"
    assert figures.more_line(0, tags) == ""
    # never more named than are left out
    assert figures.more_line(1, {"worse": 3, "good news": 0}) == "1 more in Sweep · 1 worse"


def test_the_email_line_is_the_issues_own_and_only_from_rules_14():
    body = {"more_in_sweep": 5, "more": {"worse": 1, "good news": 1}}
    assert more_text(body) == "5 more in Sweep · 1 worse · 1 good news"
    assert more_text({"more_in_sweep": 5}) == ""  # an issue made by rules 13
    assert more_text({**body, "quiet": True}) == ""
