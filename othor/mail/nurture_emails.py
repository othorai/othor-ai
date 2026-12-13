# SPDX-License-Identifier: Apache-2.0
"""The founder's emails to a free trial (0.57, owner 11 Dec 2026; the texts are the owner's,
docs/plans/v0.57-setup-emails.md "Rethink", v3): plain text from the founder, in the voice of
intelligence tradecraft, one question each, a reply the aim; no setup help. No HTML, no
images, no tracking, links as plain URLs; the footer carries the stop link and the postal
address.

Everything in braces is filled by code (`othor.nurture`) from the company's own setup: its name,
the person's first name from the sign-up, the trial's dates, the calendar link. Nothing is
counted from a customer's data and no model writes a word.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from email.utils import formataddr

from othor.core.config import Settings
from othor.mail.relay import Message

# Subjects say plainly what the email is about, no question bait or worry hooks (owner, 12 Dec
# 2026; email 1 kept). Email 7's subject carries the trial's end date, filled by code.
# Each email, in one place: its subject and its text between the greeting and the signature
# (the owner's words, v3.2, 11 Dec 2026). The greeting is code's ("Hi Rahul," or "Hi,");
# {company}, {end_date}, {purge_date} and {calendar} are filled by code. Email 3's figures are
# fixed text from the published test (othor.ai/compare/tested), the same for every company.
TEXTS: dict[str, tuple[str, str]] = {
    "1": (
        "Quick question",
        "I'm Unni. I built Othor AI after leading labs and business intelligence at "
        "Whatfix; before that I built and exited Fedena.\n\n"
        "The idea is an old one from intelligence work: a short brief every morning that "
        "says what the numbers aren't telling you, and who to ask. Governments have had it "
        "for decades. Businesses never did.\n\n"
        "Which number do you look at first when you start the day?",
    ),
    "2": (
        "The numbers worth watching first",
        "Most companies never write down what would worry them. Intelligence desks do it "
        "first, and call it indicators and warnings.\n\n"
        "If one number moved next month, which would matter most to you? Tell me, and I'll "
        "show you how Othor AI watches it.",
    ),
    "3": (
        "Othor AI, ChatGPT and Claude on the same data",
        "We compared Othor AI with ChatGPT and Claude on the same company data.\n\n"
        "Each was given 15 runs, in three ways of asking. ChatGPT and Claude both got "
        "the headline right. But asked why, neither said when the fall started, they missed "
        "the quietly lost customers in most runs, and every row went to the model.\n\n"
        "Othor AI had it ready before anyone asked, and sent no rows to a model. The full "
        "test, including what we missed: https://othor.ai/compare/tested\n\n"
        "Curious what you'd make of it?",
    ),
    "4": (
        "How Othor AI works, for your data team",
        "If someone on your side looks after data or IT, this is the page I'd send them: "
        "how Othor AI works, in five minutes. It reads in place with a read-only login, "
        "never reads personal columns, and code computes every number; the AI only writes "
        "the words.\n\n"
        "https://othor.ai/blog/how-othor-ai-works-in-five-minutes\n\n"
        "Worth forwarding?",
    ),
    "5": (
        "How each finding says how sure it is",
        'A good intelligence brief never just says "sales fell". It says how sure it is, '
        "and who can confirm.\n\n"
        "A number without a confidence is a rumour. Othor AI writes every finding that "
        "way.\n\n"
        "Worth 20 minutes for me to show you how it reads?",
    ),
    "6": (
        "A walk through your first week of briefs",
        "You've had a week of briefs. I'd like to walk you through them the way an "
        "intelligence desk would: what moved, how sure we are, and what to ask whom.\n\n"
        "Pick a time that suits: {calendar}",
    ),
    "6b": (
        "Now or later: your call",
        "Is this a this-quarter thing for you, or later?\n\n"
        "One word is fine. If it's later, I'll stop writing until then.",
    ),
    "7": (
        "Your trial ends on {end_date}",
        "The trial for {company} ends on {end_date}.\n\n"
        "If you'd like more time, reply and I'll extend it. Or bring whoever runs sales or "
        "finance to a short call, and I'll show you both what it finds in your numbers.",
    ),
    "8": (
        "One question about your trial",
        "When an operation doesn't land, intelligence teams hold an after-action review. "
        "Mine is one question.\n\n"
        "What would have made Othor AI worth keeping for you? One line is plenty. I read "
        "every reply.\n\n"
        "Your trial's data stays until {purge_date}, so it can still be reopened.",
    ),
}
KEYS = tuple(TEXTS)

SIGN = "Unni\nhttps://othor.ai"
SIGN_FIRST = "Unni\nFounder, Othor AI\nhttps://othor.ai"  # email 1 only

FOOTER = (
    "--\n"
    "You're getting these because you started a free trial of Othor AI.\n"
    'To stop them, reply "stop" or use this link: {stop}\n'
    "{postal}"
)

_HANDLE = re.compile(r"[@\d._]")


def first_name(name: str | None) -> str | None:
    """The sign-up's first name, each part capitalised ("rahul", "RAHUL" → "Rahul";
    "anne-marie" → "Anne-Marie"); None when there is none or it looks like an email handle
    (it has @, digits, dots or underscores)."""
    words = (name or "").split()
    if not words or _HANDLE.search(words[0]):
        return None
    return "-".join(p[:1].upper() + p[1:].lower() for p in words[0].split("-"))


def greeting(name: str | None) -> str:
    first = first_name(name)
    return f"Hi {first}," if first else "Hi,"


@dataclass(frozen=True)
class Facts:
    """What one email says, filled by `othor.nurture` from the company's own setup."""

    company: str
    name: str | None  # the person who signed up, as they typed it
    stop_url: str
    end_date: str = ""  # email 6: "15 Dec 2026"
    purge_date: str = ""  # email 7


def body(key: str, f: Facts, settings: Settings) -> str:
    """The email above the footer: greeting, the owner's text, the signature."""
    text = TEXTS[key][1].format(
        company=f.company,
        end_date=f.end_date,
        purge_date=f.purge_date,
        calendar=settings.nurture_calendar_url,
    )
    return f"{greeting(f.name)}\n\n{text}\n\n{SIGN_FIRST if key == '1' else SIGN}"


def footer(f: Facts, settings: Settings) -> str:
    return FOOTER.format(stop=f.stop_url, postal=settings.nurture_postal_address)


def nurture_email(key: str, f: Facts, *, to: str, settings: Settings) -> Message:
    """One founder email (`key` in KEYS) to the person who signed up: plain text only, from the
    founder, Reply-To and BCC the founder's inboxes, on the broadcast stream."""
    subject = TEXTS[key][0].format(end_date=f.end_date) if f.end_date else TEXTS[key][0]
    subject = subject.replace(" ends on {end_date}", "")  # no date known: "Your trial"
    unsub = [f"<{f.stop_url}>"]
    if settings.nurture_reply_to:
        unsub.insert(0, f"<mailto:{settings.nurture_reply_to}?subject=stop>")
    return Message(
        to=to,
        subject=subject,
        html="",
        text=f"{body(key, f, settings)}\n\n{footer(f, settings)}\n",
        sender=formataddr((settings.nurture_from_name, settings.nurture_from)),
        reply_to=settings.nurture_reply_to or None,
        bcc=settings.nurture_bcc or None,
        stream=settings.nurture_stream or None,
        headers={
            "List-Unsubscribe": ", ".join(unsub),
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
