# SPDX-License-Identifier: Apache-2.0
"""Next-step chips (Chat 2.0, 0.43): one to three under every answer, built by code.

A chip is either a question a tool can answer (`ask`: its text is posted as the owner's next line)
or a place in the app (`open`: a link to one of the app's own pages), or a step taken in place
under the answer (`here`, 0.47: posted by htmx, no page change). Each is valid by
construction: an `ask` chip names a registered tool, an `open` chip a path under a page the app
serves (a guard test checks every prefix against the app's routes). A chip's figures, if any, are
code's (rule 1): chips are written here or by a tool, never by a model."""

from __future__ import annotations

from typing import Any

# the pages an `open` chip may point to (tests/unit/chat/test_chips.py checks each is a route)
OPEN_PREFIXES = (
    "/home",
    "/sweep",
    "/ontology",
    "/brief",
    "/sources",
    "/settings",
)
MAX = 3
MAX_TEXT = 80


def ask(text: str, tool: str, line: str = "") -> dict[str, str]:
    """A next question: `tool` is the read or draft tool that answers it. `line` (0.43.2): a
    quiet line under it in "What to do next", built by code ("Region by region")."""
    out = {"kind": "ask", "text": text, "tool": tool}
    if line:
        out["line"] = line
    return out


def open_(text: str, url: str, line: str = "") -> dict[str, str]:
    """A place in the app, opened in place; `line` as for `ask`."""
    out = {"kind": "open", "text": text, "url": url}
    if line:
        out["line"] = line
    return out


def here(text: str, url: str) -> dict[str, str]:
    """A step taken in place under the answer (0.47): the owner's click posts to `url` by htmx
    and the answer shows the result below its pills, with no page change (rule 9). `url` is an
    app path as for `open`; the step is the owner's own click (rule 6)."""
    return {"kind": "here", "text": text, "url": url}


def valid(chip: Any, tools: set[str]) -> bool:
    if not isinstance(chip, dict):
        return False
    text = chip.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        return False
    if chip.get("kind") == "ask":
        return str(chip.get("tool") or "") in tools
    if chip.get("kind") in ("open", "here"):
        url = str(chip.get("url") or "")
        path = url.split("?", 1)[0].split("#", 1)[0]
        return (
            url.startswith("/")
            and not url.startswith("//")
            and any(path == p or path.startswith(p + "/") for p in (*OPEN_PREFIXES, *_plugin()))
        )
    return False


def not_asked(chips: list[dict[str, str]], question: str) -> list[dict[str, str]]:
    """The next steps without the question just asked, or one that says nearly the same
    ("What did Sweep find?" after "What did Sweep find last night?"), at most three (0.43.3)."""
    import re

    def words(t: str) -> set[str]:
        return {w for w in re.findall(r"[a-z0-9]+", str(t).lower()) if len(w) > 2}

    asked = words(question)
    out = []
    for c in chips:
        w = words(c.get("text") or "")
        same = bool(w) and bool(asked) and len(w & asked) / len(w | asked) >= 0.6
        if not (same or (w and w <= asked)):
            out.append(c)
    return out[:MAX]


def _plugin() -> tuple[str, ...]:
    """A plug-in's menu pages (0.43.3: "From Forecasts →" under an answer about that page)."""
    from othor.core import plugins

    return tuple(
        h for h in (n.href.split("?", 1)[0] for n in plugins.nav_all()) if h.startswith("/")
    )


def pick(
    candidates: list[dict[str, str]], tools: set[str], *, want: int = MAX
) -> list[dict[str, str]]:
    """The first valid chips, no two with the same text, at most `want` (three)."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for c in candidates:
        if not valid(c, tools):
            continue
        key = c["text"].strip().lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(c))
        if len(out) >= min(want, MAX):
            break
    return out
