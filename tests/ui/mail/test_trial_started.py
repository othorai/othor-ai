# SPDX-License-Identifier: Apache-2.0
"""0.58 · the trial-started email's words and links (its golden is 058_trial_started in
test_emails.py): the dates are the ones passed in, the videos and pages are the website's real
ones, the help line falls back without a support address, and no rule or pitch is copy."""

from __future__ import annotations

import re

import pytest

from othor.core.config import Settings
from othor.mail.messages import TRIAL_READING, TRIAL_VIDEOS, trial_started

SITE = Settings(
    _env_file=None,
    base_domain="othor.ai",
    mail_from_domain="othor.ai",
    support_email="support@othor.ai",
    public_site=True,
    signup="open",
)  # type: ignore[call-arg]


def _mail(settings: Settings = SITE, ends: str = "2 Jan 2027", purge: str = "1 Feb 2027"):
    return trial_started(
        to="a@b.example", company_name="Harbor Freight Lines", slug="harbor", ends_on=ends,
        purge_on=purge, days=14, settings=settings,
    )  # fmt: skip


def test_the_dates_and_links_are_the_ones_given() -> None:
    m = _mail()
    assert m.subject == "[Othor AI] Your trial with Othor AI has started"
    assert "runs until 2 Jan 2027. Briefs stop then" in m.text
    assert "removed for good on 1 Feb 2027" in m.text
    assert "Sign in: https://harbor.othor.ai/login" in m.text
    assert "https://othor.ai/demo#overview" in m.text and "https://othor.ai/demo#setup" in m.text
    assert "https://othor.ai/demo#morning-brief" in m.text
    assert "https://othor.ai/blog/how-othor-ai-works-in-five-minutes" in m.text
    assert "https://othor.ai/compare/tested" in m.text
    assert "Settings › Your data" in m.text
    assert "reads the numbers of Harbor Freight Lines and" in m.text and "Lines'" not in m.text
    assert ">Contact us</a>" in m.html
    assert 'href="https://harbor.othor.ai/login"' in m.html
    assert m.stream is None and m.bcc is None and "brief@othor.ai" in m.sender


def test_no_rule_no_pitch_no_owner() -> None:
    m = _mail()
    low = (m.subject + m.text + m.html).lower()
    for bad in ("owner", "6 am", "by 6", "computed by code", "ai-drafted", "drafts only"):
        assert bad not in low, bad
    assert "do not forward" not in low  # it carries no business data
    assert not re.search(r"\b20\d\d\b", m.text.replace("2027", ""))  # no year but the dates


@pytest.mark.parametrize(
    ("over", "want"),
    [
        ({}, "Questions? Write to support@othor.ai or use https://othor.ai/contact?topic=trial."),
        ({"public_site": False}, "Questions? Write to support@othor.ai."),
        ({"support_email": ""}, "Questions? Ask whoever runs this Othor AI."),
    ],
)
def test_the_help_line(over: dict, want: str) -> None:
    assert want in _mail(SITE.model_copy(update=over)).text


def test_the_videos_and_pages_are_the_websites() -> None:
    site = pytest.importorskip("othor_site.content")
    from othor_site import blog, tested

    titles = {v["id"]: v["title"] for v in site.DEMO_VIDEOS}
    for vid, title, _why in TRIAL_VIDEOS:
        assert titles.get(vid) == title, vid
    reading = dict(TRIAL_READING)
    assert reading["/compare/tested"] == tested.TITLE and tested.PATH == "/compare/tested"
    posts = {p["slug"]: p for p in blog.POSTS}
    path = "/blog/how-othor-ai-works-in-five-minutes"
    assert reading[path] == posts[path.removeprefix("/blog/")]["title"]
