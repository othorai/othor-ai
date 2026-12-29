# SPDX-License-Identifier: Apache-2.0
"""Pages agree with each other (the demo review, owner 21 Dec 2026): the same fact reads the same
on every page that shows it. Each check takes the pages' visible text (`test_same_counts._text`)
and returns what disagrees, so the web tests and the 100-night check
(`tests/ui/brief_100_nights.py`) run the same rules. A page that isn't given is skipped.

Keys: home, action (Action plan), sweep, report (Detailed Sweep report), issue (the Leadership
brief's page), forecasts, lookback (a Look back report)."""

from __future__ import annotations

import re

MONEY = r"₹[\d,.]+\s?(?:Cr|L)?"


def _count(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text, re.M)
    return int(m.group(1).replace(",", "")) if m else None


def _rows(text: str, start: str, stops: tuple[str, ...]) -> list[list[str]]:
    """The numbered action rows of a section: lines from a row number ('1', '2', …) to the next."""
    lines = text.split("\n")
    try:
        i = next(k for k, x in enumerate(lines) if x.startswith(start))
    except StopIteration:
        return []
    rows: list[list[str]] = []
    want = 1
    for x in lines[i + 1 :]:
        if any(x.startswith(s) for s in stops):
            break
        if x == str(want):
            rows.append([])
            want += 1
        elif rows and not x.endswith("›"):  # Action plan names the brief beside each row
            rows[-1].append(x)
    return rows


def _card_counts(home: str) -> list[int]:
    """Each brief card's '4 findings' on Home (a shared lead's card: 'N more findings')."""
    return [int(n) for n in re.findall(r"^(\d+) (?:more )?findings? ·", home, re.M)]


def problems(p: dict[str, str]) -> list[str]:
    out: list[str] = []
    home, action = p.get("home"), p.get("action")
    sweep, report, issue = p.get("sweep"), p.get("report"), p.get("issue")

    # Sweep's Findings tab and the Detailed Sweep report's "Findings" step
    if sweep and report:
        tab = _count(r"^Findings · (\d+)$", sweep)
        step = _count(r"^Findings\n(\d+)$", report)
        if tab is not None and step is not None and tab != step:
            out.append(f"Sweep says Findings · {tab}, its report's Findings step {step}")

    # the report's "In a brief" counts every finding a brief names (its items and its "Also still
    # open" list), a card's "N findings" its items only: no brief card can show more
    if home and report:
        cards = _card_counts(home)
        # since the demo review (21 Dec 2026) the step may say its parts on a line between
        inb = _count(r"^In a brief\n(?:[^\n]* still open\n)?(\d+)$", report)
        if cards and inb is not None and max(cards) > inb:
            out.append(f"Sweep report: {inb} in a brief; a brief card on Home shows {max(cards)}")

    # the Leadership card's findings and its brief page's "What needs you · N"
    if home and issue:
        m = re.search(r"Leadership brief\n.*?\n(\d+) findings? ·", home, re.S)
        n = _count(r"^What needs you\n· (\d+)$", issue)
        if m and n is not None and int(m.group(1)) != n:
            out.append(f"Home's Leadership card says {m.group(1)} findings, the brief {n}")

    # Action plan: the rows Home shows are the plan's first rows, word for word
    if home and action:
        h = _rows(home, "Today’s action plan", ("Suggested by Othor AI", "Nothing to do"))
        a = _rows(action, "What matters most today", ("Nothing to do", "Known ahead", "Recently"))
        for k, row in enumerate(h):
            if k >= len(a):
                out.append(f"Home's action plan row {k + 1} is missing from the Action plan page")
                break
            hm, am = re.findall(MONEY, " ".join(row)), re.findall(MONEY, " ".join(a[k]))
            if hm != am:
                out.append(f"action row {k + 1}: Home {hm}, Action plan {am}")
        # "nothing needs you" only when nothing does
        if re.search(r"Nothing needs you", action) and (h or any(_card_counts(home))):
            out.append(
                "Action plan says nothing needs you while Home shows "
                f"{len(h)} action rows and brief cards with {_card_counts(home)} findings"
            )
        stake = re.search(rf"({MONEY}) at stake across (\d+) items?", home)
        if stake and re.search(r"Nothing needs you", action):
            out.append(f"Action plan says nothing needs you; Home: {stake.group(0)}")

    # Forecasts: never "0 numbers forecast" beside a goal it forecasts
    fc = p.get("forecasts")
    if fc and re.search(r"\b0 numbers forecast", fc) and "at today’s pace" in fc:
        out.append("Forecasts says 0 numbers forecast and shows a goal's forecast")

    # one FY27 figure: Look back's base case and the goal's projection, unless Look back says
    # its own method beside it
    lb = p.get("lookback")
    if fc and lb:
        f27 = re.search(rf"at today’s pace ({MONEY}) against the {MONEY} goal", fc)
        b27 = re.search(rf"FY27 base case is ({MONEY})", lb) or re.search(
            rf"For FY27, at today’s pace ({MONEY})",
            lb,  # #465: from figure style 21
        )
        if f27 and b27 and f27.group(1).replace(" ", "") != b27.group(1).replace(" ", ""):
            out.append(f"FY27: Forecasts {f27.group(1)}, Look back's base case {b27.group(1)}")
    return out
