# SPDX-License-Identifier: Apache-2.0
"""0.43.5 (the 100-night run of 2 Dec, nights 067–070): the Action plan's three rows sat alone on
a nearly empty page: What's ahead filled the page before, and "Since last week" (kept whole)
didn't fit under the rows, so it took the page after. The Action plan and "Since last week" now
flow on: the plan keeps its rows together, and the week follows under them in pieces that keep
whole, so the rows always share their page."""

from __future__ import annotations

import datetime as dt
import io
from types import SimpleNamespace

import pytest
from pypdf import PdfReader

from othor.core import fmt


def _render(ahead_rows: int, open_rows: int) -> list[str]:
    weasyprint = pytest.importorskip("weasyprint")
    from othor.web.brief_pdf import FONTS, HERE, LocalOnlyFetcher, env

    day = dt.date(2026, 9, 30)
    row = {
        "name": "Net revenue",
        "says": "₹56.3 Cr expected for FY27 (₹52.2–60.4 Cr), 87% likely to miss the ₹60 Cr goal. "
        * 2,
        "weak": None,
        "confidence": None,
        "card": None,
        "chart_svg": None,
        "range_svg": None,
    }
    ctx = {
        "m": SimpleNamespace(
            brief_name="Leadership", date=day, words=SimpleNamespace(title="A night", situation="")
        ),
        "b": {"time": "06:00", "ask": None},
        "company": SimpleNamespace(name="Indigo Thread Co."),
        "logo": None,
        "kicker": "Leadership · Wed 30 Sep 2026 · 6:00 AM IST",
        "tiles": [],
        "items": [],
        "good_news": [],
        "also": [],  # brief rules 18 (0.61.0): Also worth a look
        "actions": [
            {
                "said": f"Action {n}: have someone call the 7 customers still marked active.",
                "status": "Open",
                "who": None,
                "by": "By 31 Mar",
                "money": "₹1.71 Cr",
            }
            for n in range(1, 4)
        ],
        "since": "",
        "since_word": "last week",
        "findings": [],
        "week": {
            "word": "last week",
            "line": "Last 7 days: 1 reported · 4 fixed · 8 still open.",
            "fixed": [{"title": f"Fixed item {n}", "how": "Cleared by data"} for n in range(4)],
            "open": [
                {"title": f"Still open item {n}", "days": n + 3, "trend": "worse"}
                for n in range(open_rows)
            ],
        },
        "week_svg": None,
        "ahead": [dict(row, name=f"Number {n}") for n in range(ahead_rows)],
        "appendix": False,
        "help_url": "https://example.invalid",
        "charts": False,
        "footer": "Indigo Thread Co. · Leadership",
        "sources": [],
        "run_footer": "",
        "paper": "A4",
        "fonts": {p.stem: p.as_uri() for p in sorted(FONTS.glob("*.ttf"))},
        "state_text": lambda s, c: s,
    }
    html = env.get_template("brief.html").render(**ctx)
    pdf = weasyprint.HTML(string=html, base_url=str(HERE), url_fetcher=LocalOnlyFetcher())
    data = pdf.write_pdf()
    return [p.extract_text() for p in PdfReader(io.BytesIO(data)).pages]


def _page_of(pages: list[str], text: str) -> int:
    return next(i for i, p in enumerate(pages) if text in p)


@pytest.mark.parametrize("ahead_rows", [15, 17, 19, 20, 21, 23])
def test_the_action_plan_never_sits_alone(ahead_rows: int) -> None:
    with fmt.display_tz("Asia/Kolkata"):
        pages = _render(ahead_rows, open_rows=24)
    act = _page_of(pages, "Action 1:")
    assert _page_of(pages, "Action 3:") == act  # the rows keep together
    # the page holding the rows holds more than them: the week's heading follows on it, or
    # What's ahead ends there
    on_page = pages[act]
    assert "Since last week" in on_page or "Number " in on_page, (ahead_rows, len(pages))
    if "Since last week" in on_page:  # the heading keeps its line and its first rows
        assert "Last 7 days" in on_page
