# SPDX-License-Identifier: Apache-2.0
"""What a scan may keep of a tab's personal columns: their header, and nothing under it
(docs/05 "Google Sheets", docs/security.md §1).

The Sheets API hands over a tab whole, so the worker holds every cell in memory while it finds
the tab's shape. The rows it keeps for the 10c check grid, the newest date, a column's total and
its count of different values are made from `hide`'s copy, where each personal column is blank
below its header. As everywhere, a personal column is found by its name, never by its values.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from othor.connectors.classify import _BARE_CONTACT, is_people_table, personal_kind
from othor.connectors.sheets.detect import _TOTAL, TabShape, _grid

NAME_ROWS = 50  # as far down as the owner can set the header (10c)


def hide(
    sheet: dict[str, Any], s: TabShape, personal: Collection[str]
) -> tuple[dict[str, Any], bool]:
    """The sheet with every personal column blank below its header, and whether the tab's own
    header row was blanked too, because the names stand above it: the row read as the header is
    then a row of data.

    `personal`: the personal headers of the shape. The header row can be wrong (found wrong, or
    set wrong in 10c), so a name counts in any of the first rows that looks like a header, one
    at least half as full as the row now read as the header: a band over it ("Address" above
    City, State and PIN) is not. "Total" keeps its word: it marks a row to leave out."""
    grid = _grid(sheet)
    if s.header_row is None or s.header_row > len(grid):
        return sheet, False
    header = s.header_row - 1

    def full(r: int) -> int:
        return sum(1 for v in grid[r] if v.strip())

    top = [r for r in range(min(NAME_ROWS, len(grid))) if full(r) >= 2]
    people = is_people_table(s.tab) or any(
        _BARE_CONTACT.match(v.strip().lower()) for r in top for v in grid[r]
    )
    start = {i: header for i, c in enumerate(s.columns) if c.header in personal}
    for r in top:
        if r != header and 2 * full(r) >= full(header):
            for i, v in enumerate(grid[r]):
                if v.strip() and personal_kind(v, people_table=people):
                    start[i] = min(start.get(i, r), r)
    if not start:
        return sheet, False
    out = []
    for r, row in enumerate(grid):
        new = list(row)
        for i, first in start.items():
            if r > first and i < len(new):
                m = _TOTAL.match(new[i])
                new[i] = m.group(0).strip() if m else ""
        out.append(new)
    return {**sheet, "values": out}, any(first < header for first in start.values())
