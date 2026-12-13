# SPDX-License-Identifier: Apache-2.0
"""0.57 · the founder's trial emails: the picker (othor.nurture.pick) over a table of states, then
its rules: each once, one a day, quiet around the brief time, one of 6/6b, nothing for a
founder-led or stopped trial; and the first-name rule."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import pytest

from othor.mail.nurture_emails import first_name, greeting
from othor.nurture import State, pick, quiet

T0 = dt.datetime(2026, 12, 1, 4, 0, tzinfo=dt.UTC)  # sign-up, 09:30 IST on Tue 1 Dec: day 0
H = dt.timedelta(hours=1)
D = dt.timedelta(days=1)
ENDS = T0 + 14 * D


def at(day: int, plus: dt.timedelta = dt.timedelta()) -> dt.datetime:
    """09:30 IST on day `day` (the brief is at 06:00 IST, so outside its quiet hour)."""
    return T0 + day * D + plus


def st(now: dt.datetime, **kw) -> State:
    return State(now=now, signed_up=T0, trial_ends=ENDS, **kw)


def upto(key: str) -> frozenset[str]:
    keys = ["1", "2", "3", "4", "5"]
    return frozenset(keys[: keys.index(key) + 1])


PURGE = ENDS + 30 * D
TABLE = [
    ("too soon after sign-up", st(T0 + 30 * dt.timedelta(minutes=1)), None),
    ("an hour after sign-up", st(T0 + H), "1"),
    ("email 1 only in the first 2 days", st(at(2, H), sent=frozenset({"2"})), None),
    ("day 1, after email 1", st(at(1), sent=upto("1")), None),
    ("day 2", st(at(2), sent=upto("1")), "2"),
    ("day 3, 2 not sent yet", st(at(3), sent=upto("1")), "2"),
    ("day 4", st(at(4), sent=upto("2")), "3"),
    ("day 4, 2 never went", st(at(4), sent=upto("1")), "3"),
    ("day 6", st(at(6), sent=upto("3")), "4"),
    ("day 8", st(at(8), sent=upto("4")), "5"),
    ("day 9, all sent so far", st(at(9), sent=upto("5")), None),
    ("day 10, signed in", st(at(10), sent=upto("5"), last_sign_in=at(8), has_brief=True), "6"),
    ("day 10, opened a brief", st(at(10), sent=upto("5"), last_open=at(9), has_brief=True), "6"),
    # no brief made yet (no source connected): "a week of briefs" would be untrue (12 Dec 2026)
    ("day 10, signed in, no brief", st(at(10), sent=upto("5"), last_sign_in=at(8)), "6b"),
    ("day 10, quiet", st(at(10), sent=upto("5"), last_sign_in=at(1)), "6b"),
    ("only one of 6/6b", st(at(11), sent=upto("5") | {"6"}, last_sign_in=at(1)), None),
    ("day 12", st(at(12), sent=upto("5") | {"6b"}), "7"),
    ("day 12, nothing else sent", st(at(12)), "7"),
    ("ended, not closed yet", st(ENDS + H, sent=frozenset({"7"})), None),
    ("closed a day ago", st(ENDS + D, closed=True, purge_after=PURGE), None),
    ("closed 2 days ago", st(ENDS + 2 * D + H, closed=True, purge_after=PURGE), "8"),
    ("8 once", st(ENDS + 4 * D, closed=True, purge_after=PURGE, sent=frozenset({"8"})), None),
    ("closed, purge passed", st(ENDS + 31 * D, closed=True, purge_after=PURGE), None),
]


@pytest.mark.parametrize(("why", "state", "want"), TABLE, ids=[r[0] for r in TABLE])
def test_the_picker(why: str, state: State, want: str | None) -> None:
    assert pick(state) == want, why


def test_one_a_day() -> None:
    s = st(at(2), sent=frozenset({"1"}), last_sent=at(2, -12 * H))
    assert pick(s) is None  # 12 hours since email 1
    assert pick(st(at(3), sent=frozenset({"1"}), last_sent=at(2, -12 * H))) == "2"


def test_quiet_around_the_brief_hour() -> None:
    assert pick(st(T0 + H, brief_time="10:30")) is None  # 10:30 IST is now
    assert pick(st(T0 + H, brief_time="06:00")) == "1"


@pytest.mark.parametrize(
    ("local", "brief", "want"),
    [
        ("06:00", "06:00", True),
        ("05:01", "06:00", True),
        ("06:59", "06:00", True),
        ("07:01", "06:00", False),
        ("04:59", "06:00", False),
        ("23:30", "00:15", True),  # across midnight
        ("00:30", "23:45", True),
        ("12:00", "06:00", False),
    ],
)
def test_quiet_window(local: str, brief: str, want: bool) -> None:
    assert quiet(dt.time.fromisoformat(local), brief) is want


DUE = [
    st(T0 + H),
    st(at(2), sent=upto("1")),
    st(at(10), sent=upto("5"), last_sign_in=at(9)),
    st(at(12)),
    st(ENDS + 3 * D, closed=True, purge_after=PURGE),
]


def test_founder_led_gets_nothing() -> None:
    for s in DUE:
        assert pick(s) is not None
        assert pick(replace(s, founder_led=True)) is None


def test_stopped_or_blocked_gets_nothing() -> None:
    for s in DUE:
        assert pick(replace(s, stopped=True)) is None


@pytest.mark.parametrize(
    ("name", "want"),
    [
        ("rahul", "Rahul"),
        ("RAHUL", "Rahul"),
        ("rahul sharma", "Rahul"),
        ("  priya  ", "Priya"),
        ("anne-marie dupont", "Anne-Marie"),
        ("", None),
        (None, None),
        ("rahul.k", None),
        ("rahul_k", None),
        ("rahul1987", None),
        ("rahul@acme.in", None),
    ],
)
def test_first_name(name: str | None, want: str | None) -> None:
    assert first_name(name) == want
    assert greeting(name) == (f"Hi {want}," if want else "Hi,")
