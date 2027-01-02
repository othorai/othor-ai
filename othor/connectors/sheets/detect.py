# SPDX-License-Identifier: Apache-2.0
"""Find a Google Sheets tab's shape: where the table is and how to read it (docs/05, board 10c).

Input is one sheet as the Sheets API returns it from `spreadsheets.get` with grid data reduced to
formatted values: `{"properties": {...}, "values": [[str, ...], ...], "merges": [GridRange]}`.
Rows and columns in the result are 1-based like the sheet; column letters as on screen.

Detection uses the cells only to find structure (header, totals, merges, types, units). It never
sends cells anywhere; the scan stores the shape and statistics, not the rows.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from othor.connectors.classify import Col, Sorted, TableFacts, classify, personal_columns

TabKind = Literal["table", "free_text", "pivot", "stale", "empty"]
STALE_AFTER_DAYS = 365
HEADER_SCAN_ROWS = 12  # look for the header in the first rows only

_TOTAL = re.compile(r"^\s*(grand\s+)?(sub\s*)?total\b", re.I)
# what a total's label may add without being a name (#294): the words of a period ("Dec 2026",
# "FY27", "for the 1st quarter") or a count ("12 orders"). Months are whole words, so "Total
# Marketing" is still a name
_PERIOD_OR_COUNT = re.compile(
    r"jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|"
    r"oct(ober)?|nov(ember)?|dec(ember)?|(day|date|week|month|quarter|year|period)s?|"
    r"q|qtr|h|half|fy|ytd|mtd|financial|fiscal|this|current|last|previous|end|ending|ended|"
    r"for|of|the|in|to|till|up|upto|as|on|\d+|st|nd|rd|th|"
    r"orders?|invoices?|bills?|items?|entries|rows|nos|pcs|units"
)
_COUNT_NOTE = re.compile(r"\(\s*\d[^()]*\)")  # "(12 orders)", "(1,250 customers)"
_PIVOT = re.compile(r"\b(pivot|summary)\b", re.I)
# A currency symbol can precede either plain digits or a comma-grouped amount.
_NUM = re.compile(r"^-?[₹$€]?\s*-?(?:\d+|\d{1,3}(?:,\d{2,3})+)(?:\.\d+)?%?$")
# a negative in brackets (optional leading minus; currency inside or outside)
_BRACKETS = re.compile(r"^(-?)\s*([₹$€]?)\s*\(([^()]+)\)(%?)$")
_INR = r"(?:₹|inr|rs\.?)"
_INR_SCALE = rf"\(\s*{_INR}\s*(?:in\s+)?"
_UNITS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\(\s*₹\s*/\s*m\s*\)", re.I), "inr_per_m"),
    (re.compile(rf"{_INR_SCALE}(?:l|lakhs?|lacs?)\s*\)", re.I), "lakh"),
    (re.compile(rf"{_INR_SCALE}(?:cr|crores?)\s*\)", re.I), "crore"),
    (re.compile(r"\(\s*₹\s*(k|thousand)\s*\)", re.I), "thousand"),
    (re.compile(rf"\(\s*{_INR}\s*\)", re.I), "inr"),
    # en_US sheets (#385): "Sales ($K)", "($M)", "($ thousands)"
    (re.compile(r"\(\s*\$\s*(k|thousands?)\s*\)", re.I), "thousand"),
    (re.compile(r"\(\s*\$\s*(m|mm|millions?)\s*\)", re.I), "million"),
    (re.compile(r"\(\s*%\s*\)"), "percent"),
]
UNIT_FACTOR = {
    "lakh": 100_000,
    "crore": 10_000_000,
    "thousand": 1_000,
    "million": 1_000_000,
    "inr": 1,
}
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_MONTH_NAMES = (
    "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    "|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)
# a time after a date, as in a Google Forms response sheet: "21/11/2026 10:30:00" (#326)
_TIME = re.compile(r"\s+(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?:\s?[ap]m)?$", re.I)
_DATE_FORMATS: list[tuple[str, re.Pattern[str], str]] = [
    ("dd-mm-yyyy", re.compile(r"^\d{2}-\d{2}-\d{4}$"), "%d-%m-%Y"),
    ("yyyy-mm-dd", re.compile(r"^\d{4}-\d{2}-\d{2}$"), "%Y-%m-%d"),
    ("dd/mm/yyyy", re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"), "%d/%m/%Y"),
    # en_US (#385): month first, "11/21/2026"; a column is one or the other (`column_formats`)
    ("mm/dd/yyyy", re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"), "%m/%d/%Y"),
    ("d mmm yyyy", re.compile(rf"^\d{{1,2}} ({_MONTHS})\w* \d{{4}}$", re.I), "%d %b %Y"),
    # Tally and Excel exports (#326); the month's own name only: "12-Marble-2026" is an item code
    (
        "dd-mmm-yyyy",
        re.compile(rf"^(?:0?[1-9]|[12]\d|3[01])-(?:{_MONTH_NAMES})-\d{{4}}$", re.I),
        "%d-%b-%Y",
    ),
    ("mmm yyyy", re.compile(rf"^({_MONTHS})\w* \d{{4}}$", re.I), "%b %Y"),
    ("ddd d mmm", re.compile(rf"^\w{{3}} \d{{1,2}} ({_MONTHS})\w*$", re.I), "%a %d %b"),
    ("d mmm", re.compile(rf"^\d{{1,2}} ({_MONTHS})\w*$", re.I), "%d %b"),
]
_YEARLESS = {"ddd d mmm", "d mmm"}
# "FY27", "FY26-27", "FY 2026-27": a year in two or four digits, and the one a range ends in;
# in "FY27 - 28 Feb" the second number is a day, not a year
_FY = re.compile(
    r"FY\s?(?:20)?(\d{2})(?!\d)"
    rf"(?:(?:[-–/]|\s?[-–/]\s(?!\d+ (?i:{_MONTHS})\b))(?:20)?(\d{{2}})(?!\d))?"
)
_BLANKISH = {"", "—", "-", "–", "n/a", "na"}


def col_letter(i: int) -> str:
    """0-based index → A, B, …, Z, AA."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def blankish(v: str) -> bool:
    return v.strip().lower() in _BLANKISH


def parse_number(v: str) -> float | None:
    t = v.strip().replace("−", "-")
    neg = _BRACKETS.match(t)
    if neg:
        lead = neg.group(1)
        t = "".join(p.strip() for p in neg.groups()[1:])
        if lead and "-" in t:
            return None
    if not _NUM.match(t):
        return None
    t = re.sub(r"[₹$€,()%\s]", "", t)
    try:
        n = float(t)
    except ValueError:
        return None
    return -abs(n) if neg else n


SLASH = ("dd/mm/yyyy", "mm/dd/yyyy")
# on a tab as the client returns it: the 0-based columns Google itself holds month-first (#310)
MONTH_FIRST = "x_month_first"


def _day_text(v: str) -> str:
    """A date cell's text without its time: only the day is read."""
    return _TIME.sub("", v.strip())


def date_format(v: str) -> str | None:
    """A cell's own date format. A slash date is day-first unless it can only be month-first
    ("11/21/2026"); a column settles the ones that could be either (`column_formats`)."""
    t = _day_text(v)
    for name, pat, spec in _DATE_FORMATS:
        if pat.match(t):
            if name in SLASH:
                try:
                    dt.datetime.strptime(t, spec)
                except ValueError:
                    continue
            return name
    return None


def slash_orders(v: str) -> tuple[str, ...]:
    """The orders a slash date can be read in: both for "2/1/2026", one for "22/12/2026"."""
    t = _day_text(v)
    out = []
    for name, pat, spec in _DATE_FORMATS:
        if name in SLASH and pat.match(t):
            try:
                dt.datetime.strptime(t, spec)
            except ValueError:
                continue
            out.append(name)
    return tuple(out)


def column_formats(values: Sequence[str], *, month_first: bool = False) -> tuple[str, ...]:
    """A column's date formats. The slash dates that can be read only one way settle the ones
    that could be either; a column holding both kinds keeps both, for the owner to check (#308).
    With none to settle it, `month_first` does (Google's own dates, #310), else day-first."""
    got = {f for v in values if (f := date_format(v))}
    if got & set(SLASH):
        orders = [o for v in values if (o := slash_orders(v))]
        sure = {o[0] for o in orders if len(o) == 1}
        got -= set(SLASH)
        got |= sure or {"mm/dd/yyyy" if month_first else "dd/mm/yyyy"}
    return tuple(sorted(got))


def cell_format(v: str, formats: Sequence[str]) -> str | None:
    """A cell's format read in its column: a slash date takes the column's order."""
    f = date_format(v)
    if f in SLASH and "mm/dd/yyyy" in formats and "dd/mm/yyyy" not in formats:
        return "mm/dd/yyyy"
    return f


def parse_date(v: str, fmt: str, *, year: int | None = None) -> dt.date | None:
    spec = next(s for n, _, s in _DATE_FORMATS if n == fmt)
    t = _day_text(v)
    try:
        if fmt in _YEARLESS:
            if year is None:
                return None
            if fmt == "ddd d mmm":
                t = t.split(" ", 1)[1]
                spec = "%d %b"
            # %b wants a 3-letter month; cut "Sept" etc.
            day, mon = t.split(" ", 1)
            return dt.datetime.strptime(f"{day} {mon[:3]} {year}", "%d %b %Y").date()
        if fmt in ("mmm yyyy", "d mmm yyyy"):
            parts = t.split(" ")
            parts[-2] = parts[-2][:3]
            t = " ".join(parts)
        if fmt == "dd-mmm-yyyy":
            day, mon, yr = t.split("-")
            t = f"{day}-{mon[:3]}-{yr}"
        return dt.datetime.strptime(t, spec).date()
    except ValueError:
        return None


def header_unit(header: str) -> str | None:
    for pat, unit in _UNITS:
        if pat.search(header):
            return unit
    return None


@dataclass(frozen=True)
class ColumnShape:
    letter: str
    header: str
    kind: str  # date · number · text · blank
    unit: str | None = None
    date_formats: tuple[str, ...] = ()
    distinct: int = 0
    nulls: int = 0


@dataclass(frozen=True)
class TabShape:
    tab: str
    kind: TabKind
    header_row: int | None = None
    title_rows: list[int] = field(default_factory=list)
    first_row: int | None = None
    last_row: int | None = None
    total_rows: list[int] = field(default_factory=list)
    columns: list[ColumnShape] = field(default_factory=list)
    blank_cols: list[str] = field(default_factory=list)
    notes_cols: list[str] = field(default_factory=list)
    filled_down: list[tuple[str, int]] = field(default_factory=list)
    newest_date: dt.date | None = None
    grid_rows: int = 0
    # dates written without a year on rows that carry none: read from the tab's order (10c asks
    # the owner to confirm), e.g. ("Weeks", "Oct 2026", "Jan 2027")
    yearless: tuple[str, str, str] | None = None

    @property
    def row_count(self) -> int:
        if self.first_row is None or self.last_row is None:
            return 0
        return self.last_row - self.first_row + 1

    @property
    def data_columns(self) -> list[ColumnShape]:
        return [c for c in self.columns if c.kind != "blank" and c.letter not in self.notes_cols]

    @property
    def range_a1(self) -> str:
        if not self.columns or self.first_row is None:
            return ""
        return f"A{self.first_row}:{self.columns[-1].letter}{self.last_row}"


def _grid(sheet: dict[str, Any]) -> list[list[str]]:
    rows: list[list[str]] = [
        [("" if v is None else str(v)) for v in r] for r in sheet.get("values", [])
    ]
    width = max((len(r) for r in rows), default=0)
    return [r + [""] * (width - len(r)) for r in rows]


def _nonblank(row: Sequence[str]) -> list[str]:
    return [v for v in row if v.strip()]


def _only_period_or_count(text: str) -> bool:
    """Whether the words after "Total" say no more than which period or how many: "", "Dec 2026",
    "FY27", "Q3", "for December", "(12 orders)"."""
    words = re.findall(r"\d+|[^\W\d_]+", _COUNT_NOTE.sub(" ", text).lower())
    return all(_PERIOD_OR_COUNT.fullmatch(w) for w in words)


def _is_total(row: Sequence[str]) -> bool:
    """A total row, by its first filled cell: "Total", alone or with only a period or a count. Any
    other label is a name when the row has its own date ("Total Environment Pvt Ltd"), so the row
    is data (#294)."""
    first = next((v for v in row if v.strip()), "")
    total = _TOTAL.match(first)
    if not total:
        return False
    return _only_period_or_count(first[total.end() :]) or not any(date_format(v) for v in row)


def _find_header(grid: list[list[str]]) -> int | None:
    """0-based index of the first row with ≥ 2 filled cells, none of them numbers or dates."""
    for i, row in enumerate(grid[:HEADER_SCAN_ROWS]):
        cells = _nonblank(row)
        if len(cells) >= 2 and all(parse_number(c) is None and not date_format(c) for c in cells):
            # A header is followed by data, not by more text-only rows of the same width.
            return i
    return None


def _merges(sheet: dict[str, Any]) -> list[tuple[int, int, int, int]]:
    out = []
    for m in sheet.get("merges", []) or []:
        out.append(
            (
                int(m.get("startRowIndex", 0)),
                int(m.get("endRowIndex", 0)),
                int(m.get("startColumnIndex", 0)),
                int(m.get("endColumnIndex", 0)),
            )
        )
    return out


def row_years(grid: list[list[str]], rows: list[int], dated: list[int]) -> dict[int, int]:
    """A row's own year, from a dated cell that carries one ("Oct 2026" in a Month column)."""
    out: dict[int, int] = {}
    for r in rows:
        for i in dated:
            raw = grid[r][i] if i < len(grid[r]) else ""
            f = date_format(raw) if raw.strip() else None
            if f and f not in _YEARLESS:
                d = parse_date(raw, f)
                if d is not None:
                    out[r] = d.year
                    break
    return out


def order_years(
    grid: list[list[str]], rows: list[int], col: int, known: dict[int, int], today: dt.date
) -> tuple[dict[int, int], tuple[dt.date, dt.date] | None]:
    """Years for yearless dates on rows without their own (decided 5 Nov 2026): dates run down
    the tab, a month earlier than the row before rolls the year (Dec → Jan), and the last date
    is the latest one not after today. Returns the years and the span read."""
    seq: list[tuple[int, int, int]] = []
    for r in rows:
        if r in known:
            continue
        raw = grid[r][col] if col < len(grid[r]) else ""
        f = date_format(raw) if raw.strip() else None
        if f not in _YEARLESS:
            continue
        d = parse_date(raw, f, year=2000)  # a leap year: 29 Feb parses
        if d is not None:
            seq.append((r, d.month, d.day))
    if not seq:
        return {}, None
    offsets, off, prev = [], 0, None
    for _, m, _d in seq:
        if prev is not None and m < prev:
            off += 1
        offsets.append(off)
        prev = m
    last_r, last_m, last_d = seq[-1]
    base = today.year - offsets[-1]

    def at(year: int, m: int, d: int) -> dt.date:
        try:
            return dt.date(year, m, d)
        except ValueError:
            return dt.date(year, m, 28)

    if at(base + offsets[-1], last_m, last_d) > today:
        base -= 1
    years = {r: base + o for (r, _, _), o in zip(seq, offsets, strict=True)}
    first = at(years[seq[0][0]], seq[0][1], seq[0][2])
    return years, (first, at(years[last_r], last_m, last_d))


def title_fiscal_year(grid: list[list[str]], title_rows: list[int]) -> int | None:
    """The fiscal year a title row names, by the year it ends in, as a goal's "FY27" is: "FY27"
    and "FY26-27" are both 2027. A range of any other years ("FY24-27") names none."""
    for r in title_rows:
        m = _FY.search(" ".join(grid[r - 1]))
        if m:
            first, last = int(m[1]), int(m[2] or m[1])
            return 2000 + last if m[2] is None or last == first + 1 else None
    return None


def fiscal_date(v: str, fmt: str, fiscal_year: int, start_month: int) -> dt.date | None:
    """A date written without a year, in the fiscal year that ends in `fiscal_year` and starts
    on the 1st of `start_month`: from April, "15 Nov" in FY27 is 2026 and "10 Jan" is 2027."""
    d = parse_date(v, fmt, year=2000)  # a leap year: 29 Feb parses
    if d is None:
        return None
    ends_next_year = start_month > 1 and d.month >= start_month
    return parse_date(v, fmt, year=fiscal_year - 1 if ends_next_year else fiscal_year)


def detect(
    sheet: dict[str, Any],
    *,
    today: dt.date,
    modified: dt.datetime | None = None,
    header_row: int | None = None,
    last_row: int | None = None,
    units: dict[str, str] | None = None,
    kinds: dict[str, str] | None = None,
) -> TabShape:
    """Find the table in one tab. `header_row` / `last_row` (1-based) are the owner's fixes
    from the 10c stepper and last-row selector; `units` (header → lakh, crore, thousand, inr)
    the owner's unit for a column ("values are in ₹ crore", 10c Fix with Othor AI); `kinds`
    (header → date, number, text) a confirmed tab's column kinds, which stay as confirmed when
    later edits mix other values in (#203: a date column read as text one night broke every
    number on the source; the cells that don't fit are read as empty and counted)."""
    title = str(sheet.get("properties", {}).get("title", ""))
    grid = _grid(sheet)
    month_first = set(sheet.get(MONTH_FIRST, ()))
    filled = [i for i, r in enumerate(grid) if _nonblank(r)]
    if not filled:
        return TabShape(title, "empty", grid_rows=len(grid))

    h = (header_row - 1) if header_row else _find_header(grid)
    # A confirmed tab may have been shortened above its saved header since the scan.
    if h is None or not 0 <= h < len(grid):
        return TabShape(title, "free_text", grid_rows=len(grid))
    title_rows = [i + 1 for i in range(h) if _nonblank(grid[i])]
    header = grid[h]

    # data rows: after the header to the last filled row, totals at the end left out
    end = max(filled)
    if last_row:
        end = min(end, last_row - 1)
    totals: list[int] = []
    i = end
    while i > h:
        if _is_total(grid[i]):
            totals.append(i + 1)
            i -= 1
            continue
        if not _nonblank(grid[i]):
            i -= 1
            continue
        break
    data_end = i
    # subtotal rows inside the data are left out too
    for r in range(h + 1, data_end + 1):
        if _is_total(grid[r]):
            totals.append(r + 1)
    totals.sort()
    if last_row and last_row - 1 < max(filled):
        pass  # the owner chose the last row; rows after it are simply not read
    data_idx = [r for r in range(h + 1, data_end + 1) if (r + 1) not in totals]

    # Decide which vertical merges to fill after applying the confirmed column kinds.
    merged_rows: dict[str, list[int]] = {}
    for r0, r1, c0, c1 in _merges(sheet):
        if c1 - c0 == 1 and r1 - r0 > 1 and h < r0 <= data_end:
            covered = range(r0 + 1, min(r1, data_end + 1))
            merged_rows.setdefault(col_letter(c0), []).extend(r + 1 for r in covered)

    width = max(len(header), *(len(grid[r]) for r in data_idx)) if data_idx else len(header)
    # trim empty trailing columns
    while (
        width
        and not header[width - 1].strip()
        and all(not grid[r][width - 1].strip() for r in data_idx)
    ):
        width -= 1

    cols: list[ColumnShape] = []
    blank_cols: list[str] = []
    notes_cols: list[str] = []
    newest: dt.date | None = None
    for c in range(width):
        letter = col_letter(c)
        head = header[c].strip() if c < len(header) else ""
        vals = [grid[r][c] for r in data_idx]
        present = [v for v in vals if not blankish(v)]
        if not head and not present:
            blank_cols.append(letter)
            cols.append(ColumnShape(letter, "", "blank"))
            continue
        if not head:
            notes_cols.append(letter)
            cols.append(ColumnShape(letter, "", "text", nulls=len(vals) - len(present)))
            continue
        kind = "text"
        fmts: tuple[str, ...] = ()
        if present:
            found = [date_format(v) for v in present]
            if sum(1 for f in found if f) >= 0.8 * len(present):
                kind = "date"
                fmts = column_formats(present, month_first=c in month_first)
                for v in present:
                    if (f := cell_format(v, fmts)) and f not in _YEARLESS:
                        d = parse_date(v, f)
                        if d and (newest is None or d > newest):
                            newest = d
            elif sum(1 for v in present if parse_number(v) is not None) >= 0.8 * len(present):
                kind = "number"
        kept = (kinds or {}).get(head)
        if kept in ("date", "number", "text") and kept != kind:
            kind = kept
            fmts = column_formats(present, month_first=c in month_first) if kept == "date" else ()
        # A merged amount belongs to its first row only. Repeating it inflates sums.
        if kind == "number":
            merged_rows.pop(letter, None)
        merged_blanks = len(merged_rows.get(letter, []))
        cols.append(
            ColumnShape(
                letter,
                head,
                kind,
                (units or {}).get(head)
                if (units or {}).get(head) in UNIT_FACTOR
                else header_unit(head),
                fmts,
                len(set(present)),
                max(0, len(vals) - len(present) - merged_blanks),
            )
        )

    yearless = None
    hint = title_fiscal_year(grid, title_rows)
    dated = [i for i, c in enumerate(cols) if c.kind == "date"]
    for i, shape_col in enumerate(cols):
        if hint is None and shape_col.kind == "date" and set(shape_col.date_formats) & _YEARLESS:
            known = row_years(grid, data_idx, dated)
            _years, span = order_years(grid, data_idx, i, known, today)
            if span:
                noun = "Weeks" if "week" in shape_col.header.lower() else "Dates"
                yearless = (noun, f"{span[0]:%b %Y}", f"{span[1]:%b %Y}")
            break
    shape = TabShape(
        title,
        "table",
        h + 1,
        title_rows,
        (data_idx[0] + 1) if data_idx else None,
        (data_end + 1) if data_idx else None,
        totals,
        cols,
        blank_cols,
        notes_cols,
        sorted((letter, row) for letter, rows in merged_rows.items() for row in rows),
        newest,
        len(grid),
        yearless,
    )
    if _PIVOT.search(title) or (title_rows and _PIVOT.search(" ".join(grid[title_rows[0] - 1]))):
        return _replace(shape, kind="pivot")
    stale_ref = newest
    if stale_ref is None and modified is not None:
        stale_ref = modified.date()
    if stale_ref and (today - stale_ref).days > STALE_AFTER_DAYS:
        return _replace(shape, kind="stale")
    return shape


def _replace(s: TabShape, **kw: Any) -> TabShape:
    from dataclasses import replace

    return replace(s, **kw)


def needs_check(s: TabShape) -> bool:
    """A tab is confirmed by the owner (10c) when its shape isn't the plain case."""
    if s.kind != "table":
        return False
    mixed_dates = any(len(c.date_formats) > 1 for c in s.columns)
    return bool(
        s.yearless
        or s.header_row != 1
        or s.total_rows
        or s.filled_down
        or s.blank_cols
        or s.notes_cols
        or mixed_dates
    )


_KIND_TO_COL = {"date": "date", "number": "decimal", "text": "text"}


def tab_use(s: TabShape) -> Sorted:
    """Default use of a tab, with the same rules as a database table. An ignored tab's personal
    columns are named too: it keeps no value of theirs either."""
    if s.kind in ("free_text", "empty"):
        return Sorted("ignored", "no_table")
    cols = tuple(Col(c.header, _KIND_TO_COL[c.kind]) for c in s.data_columns)
    t = TableFacts("sheet", s.tab, cols, s.row_count, s.newest_date)
    if s.kind == "pivot":
        return Sorted("ignored", "copy", personal_columns(t))
    if s.kind == "stale":
        return Sorted("ignored", "old", personal_columns(t))
    got = classify(t, dt.date.max if s.newest_date is None else s.newest_date)
    if got.use == "excluded":
        return got
    # A tab with dates is something to count or add up; without dates, a list to split by.
    if any(c.kind == "date" for c in s.data_columns):
        return Sorted("metric_source", None, got.personal)
    return Sorted("dimension", None, got.personal)
