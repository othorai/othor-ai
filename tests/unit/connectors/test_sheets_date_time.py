# SPDX-License-Identifier: Apache-2.0
"""#326: a date column was read as text when its cells carry a time, as a Google Forms
response sheet's Timestamp does ("21/11/2026 10:30:00"), or name the month between dashes, as
Tally and Excel exports do ("21-Nov-2026"). The time is dropped and the date kept."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from othor.connectors.sheets.client import month_first, unsettled_columns
from othor.connectors.sheets.detect import detect, needs_check
from othor.connectors.sheets.extract import extract_counted

TODAY = dt.date(2026, 12, 25)


def _tab(dates: list[str], head: str = "Timestamp") -> dict[str, Any]:
    return {
        "properties": {"title": "Form responses 1"},
        "values": [[head, "Amount (₹)"]] + [[d, "1,000"] for d in dates],
    }


def _read(sheet: dict[str, Any]) -> tuple[tuple[str, ...], list[dt.date], dict[str, int]]:
    s = detect(sheet, today=TODAY)
    col = s.columns[0]
    assert s.kind == "table" and col.kind == "date" and not needs_check(s)
    df, unread = extract_counted(sheet, s, today=TODAY)
    return col.date_formats, df.iloc[:, 0].tolist(), unread


@pytest.mark.parametrize(
    ("dates", "formats"),
    [
        (["21/11/2026 10:30:00", "22/11/2026 11:05:12", "01/12/2026 09:00:00"], ("dd/mm/yyyy",)),
        (["11/21/2026 10:30:00", "11/22/2026 11:05:12", "12/1/2026 9:00:00"], ("mm/dd/yyyy",)),
        (["11/21/2026 10:30 AM", "11/22/2026 1:05 pm", "12/1/2026 9:00 a.m."], ("mm/dd/yyyy",)),
        (["2026-11-21 10:30", "2026-11-22 11:05", "2026-12-01 09:00"], ("yyyy-mm-dd",)),
    ],
)
def test_a_date_with_a_time_is_read_as_its_date(dates: list[str], formats: tuple[str]) -> None:
    got, days, unread = _read(_tab(dates))
    assert got == formats and unread == {}
    assert days == [dt.date(2026, 11, 21), dt.date(2026, 11, 22), dt.date(2026, 12, 1)]


def test_a_month_named_between_dashes_is_a_date() -> None:
    got, days, unread = _read(_tab(["01-Nov-2026", "15-november-2026", "2-DEC-2026"], "Date"))
    assert got == ("dd-mmm-yyyy",) and unread == {}
    assert days == [dt.date(2026, 11, 1), dt.date(2026, 11, 15), dt.date(2026, 12, 2)]
    assert detect(_tab(["01-Nov-2026", "02-Dec-2026"], "Date"), today=TODAY).newest_date == (
        dt.date(2026, 12, 2)
    )


def test_text_and_times_alone_are_not_dates() -> None:
    sheet = _tab(["Call at 10:30", "Follow up 11:00", "Done 9:15"], "Note")
    assert detect(sheet, today=TODAY).columns[0].kind == "text"
    times = _tab(["10:30", "11:05", "09:00"], "Time")
    assert detect(times, today=TODAY).columns[0].kind != "date"
    for words in (["12-Marble-2026", "14-Decor-2026"], ["45-Nov-2026", "00-Dec-2026"]):
        assert detect(_tab(words, "Code"), today=TODAY).columns[0].kind != "date"


def test_google_settles_timestamps_that_could_be_either_way() -> None:
    """A US Forms sheet's "2/1/2026 10:30:00": Google's own day, with the time as a fraction of
    it, still says which part is the month (#310)."""
    shown = ["2/1/2026 10:30:00", "3/1/2026 9:00:00"]
    assert unsettled_columns([["Timestamp"], *[[v] for v in shown]]) == [0]
    assert month_first(shown, [46054.4375, 46082.375])
    assert not month_first(shown, [46024.4375, 46025.375])
