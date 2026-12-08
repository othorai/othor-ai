# SPDX-License-Identifier: Apache-2.0
"""A page's read-only memo (Home review #10, owner 7 Dec 2026): while a page that only reads is
built (`reading(s)`), what several of its parts read for the same key (a run's stored findings,
the company's source names, today's holds) is read once and shared. Outside `reading`, `get`
reads every time, so a write in between can never be served a stale value. Never written to the
database, never kept past the page."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

_KEY = "othor.memo"


@contextmanager
def reading(s: Any) -> Iterator[None]:
    """Share reads for the length of one read-only page build (nested calls share the outer)."""
    info = s.info
    own = _KEY not in info
    if own:
        info[_KEY] = {}
    try:
        yield
    finally:
        if own:
            info.pop(_KEY, None)


def get[T](s: Any, key: tuple[Any, ...], make: Callable[[], T]) -> T:
    """`make()` once per key inside `reading(s)`; every time outside it."""
    m = getattr(s, "info", None)
    m = m.get(_KEY) if isinstance(m, dict) else None
    if m is None:
        return make()
    if key not in m:
        m[key] = make()
    return m[key]  # type: ignore[no-any-return]
