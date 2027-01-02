# SPDX-License-Identifier: Apache-2.0
"""CSV cells that a spreadsheet won't run (VAPT L1, 28 Nov 2026).

A text cell that starts with `=`, `+`, `-`, `@`, a tab, a carriage return or a line feed is read
as a formula by Excel, Sheets and LibreOffice; so are the full-width forms (`＝`, `＋`, `－`, `＠`)
in some locales, and leading spaces don't hide the trigger. A name or a referrer could carry one
into an owner's spreadsheet. Such a cell gets a leading apostrophe, which spreadsheets show as
plain text. A real number (`-5.7`, `+3`) is left as it is, so figures stay figures.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from typing import Any

_RISKY = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")
_NUMBER = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


def cell(value: Any) -> str:
    text = "" if value is None else str(value)
    probe = text.lstrip(" ")  # spreadsheets trim leading spaces before reading a formula
    if probe.startswith(_RISKY) and not _NUMBER.match(probe):
        return "'" + text
    return text


def rows(header: list[str], body: Iterable[Iterable[Any]]) -> str:
    """The whole file: a header and rows, every cell made safe, quoted where needed."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([cell(h) for h in header])
    for r in body:
        w.writerow([cell(v) for v in r])
    return out.getvalue()
