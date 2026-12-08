# SPDX-License-Identifier: Apache-2.0
"""A small picture before a name, given by a plug-in (owner, 26 Nov 2026, style C: External
Signals' outside numbers carry their kind's icon wherever they are listed).

Looked up when a page or email is drawn, from what is already stored (a finding's detector and
slots, a brief section item's words): nothing is added to a stored finding or issue, so stored
issues and replay stay byte for byte. Each answer is a sprite symbol's name, or None (no icon).
A lookup that fails gives None: a picture never breaks a page.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

log = logging.getLogger(__name__)

Lookup = Callable[[Mapping[str, Any]], "str | None"]

_FINDING: dict[str, Lookup] = {}  # by detector: a finding (or an action row naming one)
_ITEM: dict[str, Lookup] = {}  # by brief section key: one of its items
_TITLE: list[Callable[[str], str | None]] = []  # by a title alone


def register_finding_icon(detector: str, fn: Lookup) -> None:
    _FINDING[detector] = fn


def register_item_icon(section: str, fn: Lookup) -> None:
    _ITEM[section] = fn


def _ask(fn: Lookup | None, obj: Mapping[str, Any]) -> str | None:
    if fn is None:
        return None
    try:
        got = fn(obj)
    except Exception:
        log.exception("lead icon lookup failed; drawn without it")
        return None
    return str(got) if got else None


def for_finding(f: Mapping[str, Any] | None) -> str | None:
    """A finding's icon: `f` has `detector` and, where the plug-in reads them, `slots`,
    `series` and `text.title`."""
    if not f:
        return None
    return _ask(_FINDING.get(str(f.get("detector") or "")), f)


def register_title_icon(fn: Callable[[str], str | None]) -> None:
    """A lookup by a title alone (a digest's row, which keeps no detector): None when the
    title isn't one the plug-in writes."""
    if fn not in _TITLE:
        _TITLE.append(fn)


def for_title(text: str | None) -> str | None:
    for fn in _TITLE:
        try:
            got = fn(str(text or ""))
        except Exception:
            log.exception("lead icon lookup failed; drawn without it")
            continue
        if got:
            return str(got)
    return None


def for_item(section: str | None, item: Mapping[str, Any] | None) -> str | None:
    """A brief section item's icon (`text`, `line`), by the section's key."""
    if not item or not section:
        return None
    return _ask(_ITEM.get(section), item)
