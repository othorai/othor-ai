# SPDX-License-Identifier: Apache-2.0
"""An action a plug-in offers on one of its brief section items (owner, 18 Dec 2026:
External Signals' Stop tracking on an Outside line). Looked up when the page is drawn, from the
stored item (its `link`), for an admin only; nothing is added to the stored issue, so issues and
replay stay byte for byte. A lookup that fails gives nothing: an action never breaks a page."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

log = logging.getLogger(__name__)

# (request, company, items) -> {item key: {"state": ..., "post": url, ...}}
Lookup = Callable[[Any, Any, list[Mapping[str, Any]]], "dict[str, dict[str, Any]]"]
_SECTION: dict[str, Lookup] = {}


def register(section: str, fn: Lookup) -> None:
    _SECTION[section] = fn


def for_sections(
    request: Any, company: Any, sections: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for sec in sections or []:
        key = str(sec.get("key") or "")
        fn = _SECTION.get(key)
        if fn is None:
            continue
        try:
            out[key] = fn(request, company, list(sec.get("items") or []))
        except Exception:
            log.exception("brief item actions failed; drawn without them")
    return out
