# SPDX-License-Identifier: Apache-2.0
"""Share (0.42, docs/plans/brief-share.md): Othor AI's one suggested recipient, worked out by
code from the Business Model's owners, the brief's items and the members. No model, no rows."""

from __future__ import annotations

import re

from othor.briefs import share
from othor.briefs.share import Person

OWNERS = [
    {"name": "Priya Menon", "role": "Head of Sales", "areas": ["customer", "sales"]},
    {"name": "Ravi Shah", "role": "Finance head", "areas": ["cash"]},
    {"name": "Anil Rao", "role": "Plant head", "areas": ["lead"]},
]


def _item(fp: str, *names: str) -> dict:
    return {"fingerprint": fp, "text": {"owners": [{"name": n, "role": ""} for n in names]}}


WEEK = [
    _item("a", "Anil Rao"),
    _item("b", "Anil Rao"),
    _item("c", "Ravi Shah"),
    _item("a", "Anil Rao"),
]
MEMBERS = [
    Person("Uday Kamath", "uk@indigothread.example"),
    Person("Meera Iyer", "meera@indigothread.example"),
]


def _suggest(**kw):  # type: ignore[no-untyped-def]
    args = {
        "ask_to": "Priya Menon",
        "owners": OWNERS,
        "week_items": WEEK,
        "members": MEMBERS,
        "on_brief": [Person("Uday Kamath", "uk@indigothread.example")],
        "with_a_brief": {"uk@indigothread.example"},
    }
    return share.suggest(**{**args, **kw})


def test_the_ask_today_owner_first() -> None:
    got = _suggest()
    assert got is not None
    assert (got.name, got.role, got.email, got.kind) == (
        "Priya Menon",
        "Head of Sales",
        "",
        "ask_today",
    )
    assert got.reason == "Today’s question is for Priya"


def test_a_known_email_comes_from_the_members() -> None:
    members = [*MEMBERS, Person("Priya Menon", "priya@indigothread.example")]
    got = _suggest(members=members, with_a_brief={"uk@indigothread.example"})
    assert got is not None and got.email == "priya@indigothread.example"


def test_then_the_owner_of_most_of_this_weeks_items() -> None:
    on = [Person("Uday Kamath", "uk@indigothread.example"), Person("Priya Menon", "p@x.example")]
    got = _suggest(on_brief=on)
    assert got is not None
    # Anil owns two different items this week (the same item twice counts once)
    assert (got.name, got.kind, got.reason) == ("Anil Rao", "owner", "Owns 2 of this week’s items")


def test_then_a_member_with_no_brief() -> None:
    on = [
        Person("Uday Kamath", "uk@indigothread.example"),
        Person("Priya Menon", "p@x.example"),
        Person("Anil Rao", "anil@x.example"),
        Person("Ravi Shah", "ravi@x.example"),
    ]
    got = _suggest(on_brief=on)
    assert got is not None
    assert (got.name, got.email, got.kind, got.reason) == (
        "Meera Iyer",
        "meera@indigothread.example",
        "member",
        "Gets no brief yet",
    )


def test_none_when_everyone_is_on_it() -> None:
    on = [
        Person("Uday Kamath", "uk@indigothread.example"),
        Person("Priya Menon", "p@x.example"),
        Person("Anil Rao", "anil@x.example"),
        Person("Ravi Shah", "ravi@x.example"),
        Person("Meera Iyer", "meera@indigothread.example"),
    ]
    assert _suggest(on_brief=on) is None
    # a member who gets another brief isn't "no brief yet"
    assert (
        _suggest(
            on_brief=on[:4], with_a_brief={"uk@indigothread.example", "meera@indigothread.example"}
        )
        is None
    )


def test_never_someone_who_left_or_was_taken_off() -> None:
    """`on_brief` holds every row of the brief, unsubscribed, removed and bounced too: none of
    them is suggested again (matched by name or email, any case)."""
    gone = [
        Person("priya menon", "", status="unsubscribed"),
        Person("", "ANIL@x.example", status="removed"),
    ]
    members = [*MEMBERS, Person("Anil Rao", "anil@x.example")]
    got = _suggest(
        on_brief=[Person("Uday Kamath", "uk@indigothread.example"), *gone], members=members
    )
    assert got is not None and got.name == "Ravi Shah"


def test_the_reason_is_plain_words_from_code() -> None:
    """No model writes it: a template with one computed count, never a ₹ figure."""
    for kw in ({}, {"ask_to": None}, {"ask_to": None, "week_items": []}):
        got = _suggest(**kw)
        assert got is not None
        assert "₹" not in got.reason and not re.search(r"\d+\.\d", got.reason)
        assert got.reason in (
            "Today’s question is for Priya",
            "Owns 2 of this week’s items",
            "Gets no brief yet",
        )


def test_the_schedule_line() -> None:
    assert share.sent_line({"schedule": "daily", "time": "06:00"}).startswith(
        "Emailed every day at 6:00 AM"
    )
    assert share.sent_line({"schedule": "weekdays", "time": "07:30"}).startswith(
        "Emailed on weekdays at 7:30 AM"
    )
    assert share.sent_line({"schedule": "weekly", "on": "mon", "time": "06:00"}).startswith(
        "Emailed every Monday at 6:00 AM"
    )
    assert share.sent_line({"schedule": "monthly", "on": "1", "time": "06:00"}).startswith(
        "Emailed on the 1st of each month at 6:00 AM"
    )
