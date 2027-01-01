# SPDX-License-Identifier: Apache-2.0
"""One Contact us form (owner, 17 Nov 2026): the website's /contact and the app's side panel,
the topic set by the link that opened it. Stored in access_request (only othor.core.auth touches
it) and emailed to support. Hosted only: without the website, links stay mailto."""

from __future__ import annotations

from typing import Any

# (value, what the owner sees in the select)
TOPICS: list[tuple[str, str]] = [
    ("demo", "A demo of Othor AI"),
    ("sales", "The Enterprise Edition or pricing"),
    ("trial", "Continuing after the free trial"),
    ("self-hosting", "Running Othor AI on our own servers"),
    ("ai", "Raising the monthly AI allowance"),
    ("partner", "A partnership"),
    ("other", "Something else"),
]
# what the website's form offers (owner, 1 Jan 2027); the other two are for customers, from the app
WEBSITE_TOPICS = ("demo", "sales", "self-hosting", "partner", "other")
# the email's subject line, per topic
SUBJECTS = {
    "demo": "Demo",
    "partner": "Partnership",
    "sales": "Sales",
    "trial": "Continue after the trial",
    "self-hosting": "Self-hosting",
    "ai": "AI allowance",
    "other": "Contact",
}
# a topic where a message is optional: the topic says it all
MESSAGE_OPTIONAL = {"trial", "ai"}

# how many people work there, as a range (Request access, owner 10 Nov 2026)
TEAM_SIZES = [
    ("under-50", "Fewer than 50"),
    ("50-199", "50 to 199"),
    ("200-999", "200 to 999"),
    ("1000-plus", "1,000 or more"),
]

# "How did you hear about us?" (22 Dec 2026, getting cited in AI answers, item 6): one optional
# select on the website's sign-up and Contact us forms, shown only with the website. The AI
# assistants first, each by name, then the usual others. Stored as an event, never with the
# visitor's address or email.
HEARD_AI = [
    ("ai-chatgpt", "ChatGPT"),
    ("ai-perplexity", "Perplexity"),
    ("ai-gemini", "Gemini or Google AI"),
    ("ai-claude", "Claude"),
    ("ai-copilot", "Copilot"),
    ("ai-other", "Another AI assistant"),
]
HEARD_OTHER = [
    ("search", "A search engine"),
    ("linkedin", "LinkedIn"),
    ("colleague", "A colleague or friend"),
    ("event", "An event"),
    ("other", "Somewhere else"),
]
# (group label or "", options): the select's groups
HEARD = [("An AI assistant", HEARD_AI), ("", HEARD_OTHER)]


def heard(value: str | None) -> str:
    """A known answer, or "" (the question is optional; anything else is dropped)."""
    return value if value in dict(HEARD_AI + HEARD_OTHER) else ""


def topic(value: str | None) -> str:
    """A known topic, or "" when none was named: the form then asks (owner, 22 Nov 2026: Something
    else is never the default choice or the headline)."""
    return value if value in dict(TOPICS) else ""


NO_TOPIC_LINE = "How can we help?"  # the headline when no topic was named


def website_topics(chosen: str) -> list[tuple[str, str]]:
    """The website form's choices, with the link's own topic when it isn't one of them."""
    return [(v, t) for v, t in TOPICS if v in WEBSITE_TOPICS or v == chosen]


def first_errors(email: str, topic_: str) -> dict[str, str]:
    """The website form's first step: who to answer, and about what."""
    found = errors("-", email, "-", topic_, "-")
    return {k: v for k, v in found.items() if k in ("email", "topic")}


def errors(
    name: str, email: str, company: str, topic_: str, message: str, team_size: str = ""
) -> dict[str, str]:
    out: dict[str, str] = {}
    if not name:
        out["name"] = "Enter your name."
    if "@" not in email or "." not in email.split("@")[-1]:
        out["email"] = "Enter your work email."
    if not company:
        out["company"] = "Enter the company name."
    if topic_ not in dict(TOPICS):
        out["topic"] = "Choose what it’s about."
    if team_size and team_size not in dict(TEAM_SIZES):
        out["team_size"] = "Choose how many people work there."
    if not message and topic_ not in MESSAGE_OPTIONAL:
        out["message"] = "Tell us what you need."
    return out


def short_errors(email: str, message: str) -> dict[str, str]:
    """A page's short message form (/ceo-office, owner, 1 Jan 2027): a message and a work email;
    name and company are optional there."""
    said = errors("-", email, "-", "other", message)
    return {k: v for k, v in said.items() if k in ("email", "message")}


def available(settings: Any) -> bool:
    """The form exists: the public website is on and a website plug-in is installed."""
    from othor.core import plugins

    return bool(settings.public_site and plugins.root_page() is not None)
