# SPDX-License-Identifier: Apache-2.0
"""Why a source wasn’t read, in plain words (#203, non-negotiable 10). A night step that fails
keeps the exception's name and the driver's code for logs and provenance (`error`, `code`); what
the owner reads (the run page, the "Source not read" email, the source's health) is one plain
sentence from here, never a class name such as "ConversionException" and never the driver's
message, which can quote SQL or a value."""

from __future__ import annotations

import re

MIXED = "A column in it mixes dates or numbers with text, so its numbers couldn’t be worked out."
CHANGED = "A table or column it reads has changed since the last scan."
NO_ANSWER = "It didn’t answer in time, or refused the connection."
ERROR = "It answered with an error, so its numbers couldn’t be worked out."

_BY_NAME = {
    "ConversionException": MIXED,
    "InvalidInputException": MIXED,
    "OutOfRangeException": MIXED,
    "DataError": MIXED,
    "CatalogException": CHANGED,
    "BinderException": CHANGED,
    "ProgrammingError": CHANGED,
    "OperationalError": NO_ANSWER,
    "InterfaceError": NO_ANSWER,
    "TimeoutError": NO_ANSWER,
    "ConnectionError": NO_ANSWER,
    "ConnectionRefusedError": NO_ANSWER,
    "OSError": NO_ANSWER,
    "IOException": NO_ANSWER,
    "SheetsUnavailable": NO_ANSWER,
}
# a bare exception name ("ConversionException", "duckdb.ConversionException")
_CLASS = re.compile(r"^(?:[a-z_][\w]*\.)*([A-Z][A-Za-z0-9]*(?:Error|Exception|Timeout))$")


def plain_reason(e: BaseException) -> str:
    """The owner's sentence for an exception, by its class and its bases."""
    for cls in type(e).__mro__:
        if cls.__name__ in _BY_NAME:
            return _BY_NAME[cls.__name__]
    return ERROR


def plain(text: str | None) -> str:
    """A stored reason as the owner reads it: an exception's name (runs before #203 stored
    those) becomes its sentence; a reason already in words stays as it is."""
    t = (text or "").strip()
    m = _CLASS.match(t)
    if not m:
        return t
    return _BY_NAME.get(m.group(1), ERROR)
