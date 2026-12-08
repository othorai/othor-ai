# SPDX-License-Identifier: Apache-2.0
"""#312.7: "should I worry?" only ends a question about a move in the bad direction."""

from othor.chat import suggest


def test_good_news_is_never_asked_should_i_worry():
    bad, good = ("Overdue stepped up", "", False), ("Truck fill stepped up", "", True)
    assert suggest._endings([bad, bad, bad]) == [
        "what's behind it?",
        "should I worry?",
        "what's behind it?",
    ]
    assert suggest._endings([bad, good]) == ["what's behind it?", "what's behind it?"]
    assert suggest._endings([("a", False), ("b", True)])[1] == "what's behind it?"
