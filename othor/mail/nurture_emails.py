# SPDX-License-Identifier: Apache-2.0
"""The founder's emails to a free trial (0.57, owner 11 Dec 2026; the texts are the owner's,
docs/plans/v0.57-setup-emails.md "Rethink", v3): plain text from the founder, in the voice of
intelligence tradecraft, one question each, a reply the aim; no setup help. No HTML, no
images, no tracking, links as plain URLs; the footer carries the stop link and the postal
address.

Everything in braces is filled by code (`othor.nurture`) from the company's own setup: its name,
the person's first name from the sign-up, the trial's dates. Nothing is
counted from a customer's data and no model writes a word.
"""

from __future__ import annotations

import html as _h
import re
from dataclasses import dataclass
from email.utils import formataddr

from othor.core.config import Settings
from othor.mail.relay import Message

# Subjects say plainly what the email is about, no question bait or worry hooks (owner, 12 Dec
# 2026; email 1 kept). Email 7's subject carries the trial's end date, filled by code.
# Each email, in one place: its subject and its text between the greeting and the signature
# (the owner's words, v3.2, 11 Dec 2026). The greeting is code's ("Hi Rahul," or "Hi,");
# {company}, {end_date} and {purge_date} are filled by code (no booking link in an outbound
# email unless they ask, owner 15 Dec 2026). Email 3's figures are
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
        "leaves personal columns out, and code computes every number; the AI only writes "
        "the words. The methods and the statistics behind every finding are on "
        "https://othor.ai/engineering\n\n"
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
        "Reply with a day and time that suits you, and I'll send an invite.",
    ),
    "6b": (
        "Now or later: your call",
        "Is this a this-quarter thing for you, or later?\n\n"
        "One word is fine. If it's later, I'll stop writing until then. Meanwhile you can "
        "see a full week of briefs on our sample company, from the menu in Othor AI.",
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

# The sample track (owner, 13 Dec 2026; docs/plans/sample-signup.md): to a visitor exploring a
# sample company, until they set up their own (then the trial track above starts that day).
# {sample} is the copy's name ("Indigo Thread Co."), {short} without its "Co." ("Indigo
# Thread"), {url} the copy's address, {end_date} the day it closes, {tests} the statistical tests
# of its newest night (counted by the run), {bill} the measured morning bill ("2¢"): all filled by
# code.
SAMPLE_TEXTS: dict[str, tuple[str, str]] = {
    "S1": (
        "Quick question",
        "I'm Unni. I built Othor AI after leading labs and business intelligence at "
        "Whatfix; before that I built and exited Fedena.\n\n"
        "The idea is an old one from intelligence work: a short brief every morning that "
        "says what the numbers aren't telling you, and who to ask. Governments have had it "
        "for decades. Businesses never did.\n\n"
        "You're looking around {sample}, a company we invented with real patterns hidden in "
        "its data. If it were your business, which number would you look at first when you "
        "start the day?",
    ),
    "S2": (
        "Three things to look at in {sample}",
        "Three places worth five minutes in the sample:\n\n"
        "1. This morning's brief: what changed overnight, how sure it is, and who to ask.\n"
        "2. Any finding: open it and see the test, the SQL and the run behind every figure.\n"
        "3. Ask Othor AI a question about the business, in plain words.\n\n"
        "{url}\n\n"
        "Which one surprised you?",
    ),
    "S3": (
        "Othor AI, ChatGPT and Claude on the same data",
        "We compared Othor AI with ChatGPT and Claude on the same company data.\n\n"
        "Each was given 15 runs, in three ways of asking. ChatGPT and Claude both got "
        "the headline right. But asked why, neither said when the fall started, they missed "
        "the quietly lost customers in most runs, and every row went to the model.\n\n"
        "Othor AI had it ready before anyone asked, and sent no rows to a model. The full "
        "test, including what we missed: https://othor.ai/compare/tested\n\n"
        "The company in that test is {tested}. Curious what "
        "you'd make of it?",
    ),
    "S4": (
        "How sure is a finding?",
        'A good intelligence brief never just says "sales fell". It says how sure it is, '
        "and who can confirm.\n\n"
        "Every night Othor AI runs {tests} statistical tests on the sample, and a change "
        "becomes a finding only when it clears one bar for all of them together, so chance "
        "doesn't pass as a finding. Each one then says how sure it is: Fact, Likely or Check "
        "this.\n\n"
        "A number without a confidence is a rumour. Worth 20 minutes for me to show you how "
        "it reads?",
    ),
    "S5": (
        "What it takes to see your own numbers",
        "When you want the same brief on your own numbers: connect your database or Google "
        "Sheets with a read-only login, confirm the numbers Othor AI drafts, and the first "
        "brief arrives the next morning. It takes an afternoon, and then costs about {bill} a "
        "day in AI.\n\n"
        "You can start from inside the sample: Next steps, then Set up your own company. Or "
        "reply with a day and time that suits you, and I'll walk you through it.\n\n"
        "Is this a this-quarter thing for you, or later?",
    ),
    "S6": (
        "Your sample closes on {end_date}",
        "Your copy of {sample} closes on {end_date}.\n\n"
        "If you'd like more time with it, reply and I'll extend it. Or bring whoever runs "
        "sales or finance to a short call, and I'll show you both what it would find in your "
        "numbers.",
    ),
    "S7": (
        "One question about the sample",
        "When an operation doesn't land, intelligence teams hold an after-action review. "
        "Mine is one question.\n\n"
        "What would have made you try Othor AI on your own numbers? One line is plenty. I "
        "read every reply.",
    ),
}
SAMPLE_KEYS = tuple(SAMPLE_TEXTS)

# the founder's full name, with the phone number right below it (owner, 15 Dec 2026): both come
# from the install's settings (env on othor.ai), never from the public tree; the full name
# falls back to the sender's name, then to the first name the emails were first signed with
SIGN_NAME = "Unni"
SIGN = "{name}\nhttps://othor.ai"
SIGN_FIRST = "{name}\nFounder, Othor AI\nhttps://othor.ai"  # email 1 only


def signature(key: str, settings: Settings) -> str:
    """The sign-off: full name, the phone number below it when the install sets one, then (email
    1 only) the title, then the website."""
    full = settings.nurture_sign_name.strip() or settings.nurture_from_name.strip() or SIGN_NAME
    name = full + (f"\n{settings.nurture_phone.strip()}" if settings.nurture_phone.strip() else "")
    return (SIGN_FIRST if key in ("1", "S1") else SIGN).format(name=name)


FOOTER = '--\n{why}\nTo stop them, reply "stop" or unsubscribe: {stop}\n{postal}'

WHY = "You're getting these because you started a free trial of Othor AI."
WHY_SAMPLE = "You're getting these because you signed up to explore a sample company on Othor AI."

_HANDLE = re.compile(r"[@\d._]")


def first_name(name: str | None) -> str | None:
    """The sign-up's first name, each part capitalised ("rahul", "RAHUL" → "Rahul";
    "anne-marie" → "Anne-Marie"); None when there is none or it looks like an email handle
    (it has @, digits, dots or underscores) or has no letter ("-")."""
    words = (name or "").split()
    if not words or _HANDLE.search(words[0]) or not any(c.isalpha() for c in words[0]):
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
    end_date: str = ""  # email 7 and S6: "15 Dec 2026"
    purge_date: str = ""  # email 8
    url: str = ""  # S2: the sample copy's address
    tests: str = ""  # S4: the statistical tests of the copy's newest night ("294")
    bill: str = ""  # S5: the measured morning bill ("2¢")


def body(key: str, f: Facts, settings: Settings) -> str:
    """The email above the footer: greeting, the owner's text, the signature."""
    text = _text(key).format(**_fills(f, settings))
    return f"{greeting(f.name)}\n\n{text}\n\n{signature(key, settings)}"


def _text(key: str) -> str:
    return (SAMPLE_TEXTS[key] if key in SAMPLE_TEXTS else TEXTS[key])[1]


def short_name(company: str) -> str:
    """A company's name without a trailing "Co." or "Ltd." ("Indigo Thread Co." → "Indigo
    Thread")."""
    return re.sub(r"\s+(Co\.|Ltd\.|Inc\.|LLC|Pvt\. Ltd\.)$", "", company.strip())


# the company in the /compare/tested test (S3): Indigo Thread, one of the two sample companies
TESTED = "Indigo Thread"


def tested(company: str) -> str:
    """S3's "The company in that test is …": the sample the visitor explores, or the other one."""
    short = short_name(company)
    if short == TESTED:
        return f"the same {short} you've been exploring"
    return f"{TESTED}, our other sample company"


def _fills(f: Facts, settings: Settings) -> dict[str, str]:
    return {
        "tested": tested(f.company),
        "company": f.company,
        "sample": f.company,
        "short": short_name(f.company),
        "end_date": f.end_date,
        "purge_date": f.purge_date,
        "url": f.url,
        "tests": f.tests,
        "bill": f.bill,
        "calendar": settings.nurture_calendar_url,
    }


def footer(f: Facts, settings: Settings, key: str = "1") -> str:
    why = WHY_SAMPLE if key in SAMPLE_TEXTS else WHY
    return FOOTER.format(why=why, stop=f.stop_url, postal=settings.nurture_postal_address)


_URL = re.compile(r"https?://[^\s<>\"]+")
FOOTER_HTML = (
    "--<br>{why}<br>To stop them, reply &quot;stop&quot; or "
    '<a href="{stop}">unsubscribe</a>.<br><br>{postal}'
)


def _shown(url: str) -> str:
    """A link's words in the HTML twin: the address without its scheme, query or trailing
    slash ("https://othor.ai/compare/tested" → "othor.ai/compare/tested")."""
    return re.sub(r"^https?://", "", url).split("?", 1)[0].rstrip("/")


def _linked(text: str) -> str:
    """Plain text as HTML: escaped, each address a link under its short words, lines kept."""
    out, at = [], 0
    for m in _URL.finditer(text):
        out.append(_h.escape(text[at : m.start()]))
        url = m.group(0)
        out.append(f'<a href="{_h.escape(url)}">{_h.escape(_shown(url))}</a>')
        at = m.end()
    out.append(_h.escape(text[at:]))
    return "".join(out).replace("\n", "<br>")


def html_twin(key: str, f: Facts, settings: Settings) -> str:
    """The same email as minimal HTML (owner, 14 Dec 2026: "the url in footer should be a url on
    the text, not the full url"): no images, no styling beyond the reader's own, every address a
    link under short words, the stop link under "unsubscribe" (14 Dec). The text part keeps
    full addresses for mail readers without HTML."""
    why = WHY_SAMPLE if key in SAMPLE_TEXTS else WHY
    foot = FOOTER_HTML.format(
        why=_h.escape(why),
        stop=_h.escape(f.stop_url),
        postal=_quiet_postal(settings.nurture_postal_address),
    )
    return f"<div>{_linked(body(key, f, settings))}<br><br>{foot}</div>\n"


POSTAL_GREY = "#8A94A3"


def _quiet_postal(address: str) -> str:
    """The postal address in the HTML twin, quiet and not a link (owner, 15 and 27 Dec 2026: mail
    apps turned it into a maps link). It sits in an anchor that goes nowhere: Gmail makes no link
    inside an anchor. Breaks between the digits, or between the words, did not stop it (tested in
    Gmail, 27 Dec)."""
    shown = _h.escape(address).replace("\n", "<br>")
    return f'<a style="color:{POSTAL_GREY};text-decoration:none">{shown}</a>'


def nurture_email(key: str, f: Facts, *, to: str, settings: Settings) -> Message:
    """One founder email (`key` in KEYS) to the person who signed up: plain text only, from the
    founder, Reply-To and BCC the founder's inboxes, on the broadcast stream; plain text with a
    minimal HTML twin whose links sit on short words."""
    raw = (SAMPLE_TEXTS[key] if key in SAMPLE_TEXTS else TEXTS[key])[0]
    raw = raw.replace(" ends on {end_date}", "") if not f.end_date else raw  # "Your trial"
    subject = raw.format(**_fills(f, settings))
    unsub = [f"<{f.stop_url}>"]
    if settings.nurture_reply_to:
        unsub.insert(0, f"<mailto:{settings.nurture_reply_to}?subject=stop>")
    return Message(
        to=to,
        subject=subject,
        html=html_twin(key, f, settings),
        text=f"{body(key, f, settings)}\n\n{footer(f, settings, key)}\n",
        sender=formataddr((settings.nurture_from_name, settings.nurture_from)),
        reply_to=settings.nurture_reply_to or None,
        bcc=settings.nurture_bcc or None,
        stream=settings.nurture_stream or None,
        headers={
            "List-Unsubscribe": ", ".join(unsub),
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
