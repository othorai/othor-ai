# SPDX-License-Identifier: Apache-2.0
"""0.57 · the founder's emails to a trial (othor.mail.nurture_emails), as goldens for the sample
company, and what every one of them must be: plain text with a minimal HTML twin whose links
sit on short words (no images, no styling), from the founder with Reply-To and BCC his
inboxes, on the broadcast stream, under 100 words above the footer, ending with
https://othor.ai before the footer, the stop link and the postal address under it, a
List-Unsubscribe header, and none of the words the owner ruled out.

Regenerate on purpose: OTHOR_UPDATE_GOLDEN=1 uv run pytest tests/ui/mail/test_nurture_emails.py
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from othor.core.config import Settings
from othor.mail.nurture_emails import KEYS, POSTAL_GREY, Facts, body, nurture_email
from othor.mail.relay import Message

GOLDEN = Path(__file__).parent / "golden"
ST = Settings(
    _env_file=None,
    base_domain="othor.ai",
    mail_from_domain="othor.ai",
    nurture_from="founder@indigothread.example",
    nurture_from_name="Asha Varma",
    nurture_reply_to="founder+replies@indigothread.example",
    nurture_bcc="founder+sent@indigothread.example",
)  # type: ignore[call-arg]
STOP = "https://othor.ai/emails/stop?t=STOP-TOKEN"
FACTS = Facts(
    company="Indigo Thread Co.",
    name="uday kamath",
    stop_url=STOP,
    end_date="15 Dec 2026",
    purge_date="14 Jan 2027",
)


def emails() -> dict[str, Message]:
    return {k: nurture_email(k, FACTS, to="uk@indigothread.example", settings=ST) for k in KEYS}


EMAILS = emails()


def assert_twin(msg: Message) -> None:
    """The HTML twin (owner, 14 Dec 2026): the footer's stop link sits on "unsubscribe", no address
    is shown in full (each link's words drop the scheme and query), no image or style."""
    h = msg.html
    assert f'or <a href="{STOP}">unsubscribe</a>.' in h and "this link" not in h
    assert '<a href="https://othor.ai">othor.ai</a>' in h
    shown = re.findall(r">([^<]*)</a>", h)
    assert shown and not any(w.startswith("http") or "?" in w for w in shown), shown
    # no styling but the postal address's lighter grey (owner, 15 Dec 2026)
    bare = h.replace(f'<span style="color:{POSTAL_GREY};text-decoration:none">', "<span>")
    assert "<img" not in h and "style=" not in bare and "<style" not in h


def test_the_html_twin_says_what_the_text_says() -> None:
    msg = EMAILS["2"]
    words = re.sub(
        r"<[^>]+>",
        " ",
        msg.html.replace("&#x27;", "'").replace("&quot;", '"').replace("&zwnj;", ""),
    )
    for line in msg.text.split("\n"):
        for w in re.sub(r"https?://\S+", " ", line).split():
            assert w.rstrip(":") in words, w


def test_seven_emails() -> None:
    assert list(EMAILS) == ["1", "2", "3", "4", "5", "6", "6b", "7", "8"]


@pytest.mark.parametrize("key", KEYS)
def test_golden(key: str) -> None:
    msg = EMAILS[key]
    got = f"Subject: {msg.subject}\n\n{msg.text}"
    path = GOLDEN / f"057_trial_{key}.txt"
    if os.environ.get("OTHOR_UPDATE_GOLDEN") == "1" or not path.exists():
        path.write_text(got)
    assert got == path.read_text(), f"{path.name} changed; review it, then OTHOR_UPDATE_GOLDEN=1"


@pytest.mark.parametrize("key", KEYS)
def test_plain_text_from_the_founder(key: str) -> None:
    msg = EMAILS[key]
    assert msg.images == () and msg.files == ()
    assert_twin(msg)
    assert msg.sender == "Asha Varma <founder@indigothread.example>"
    assert msg.reply_to == "founder+replies@indigothread.example"
    assert msg.bcc == "founder+sent@indigothread.example"
    assert msg.stream == "broadcast"
    assert msg.headers["List-Unsubscribe"] == (
        f"<mailto:founder+replies@indigothread.example?subject=stop>, <{STOP}>"
    )
    assert msg.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    eml = msg.to_email()
    assert (
        eml["Bcc"] == "founder+sent@indigothread.example"
        and eml.get_content_type() == "multipart/alternative"
    )


@pytest.mark.parametrize("key", KEYS)
def test_short_one_ask_ending_with_the_site_then_the_footer(key: str) -> None:
    msg = EMAILS[key]
    top = body(key, FACTS, ST)
    assert len(top.split()) < 100, len(top.split())
    assert top.startswith("Hi Uday,\n\n") and top.endswith("\nhttps://othor.ai")
    head, foot = msg.text.split("\n--\n", 1)
    assert head.rstrip() == top
    assert STOP in foot and ST.nurture_postal_address in foot
    assert "You're getting these because you started a free trial of Othor AI." in foot
    assert ("Founder, Othor AI" in top) is (key == "1")


@pytest.mark.parametrize("key", KEYS)
def test_words_ruled_out(key: str) -> None:
    words = (EMAILS[key].subject + " " + EMAILS[key].text).lower()
    for bad in (
        "owner",
        "ai-drafted",
        "drafted by ai",
        "written by ai",
        "computed by code",
        "automated",
        "by 6 am",
        "demo",
        "{",
    ):
        assert bad not in words, bad


def test_the_fills() -> None:
    subjects = [m.subject for m in EMAILS.values()]
    assert subjects == [
        "Quick question",
        "The numbers worth watching first",
        "Othor AI, ChatGPT and Claude on the same data",
        "How Othor AI works, for your data team",
        "How each finding says how sure it is",
        "A walk through your first week of briefs",
        "Now or later: your call",
        "Your trial ends on 15 Dec 2026",
        "One question about your trial",
    ]
    # plain subjects from email 2 on (owner, 12 Dec 2026): no question bait, no worry hooks
    for m in list(EMAILS.values())[1:]:
        assert "?" not in m.subject and "worry" not in m.subject.lower(), m.subject
    assert "https://othor.ai/compare/tested" in EMAILS["3"].text
    assert "https://othor.ai/blog/how-othor-ai-works-in-five-minutes" in EMAILS["4"].text
    # no booking link in an outbound email unless they ask (owner, 15 Dec 2026): ask for a time
    assert "Reply with a day and time that suits you" in EMAILS["6"].text
    for m in [*EMAILS.values(), *SAMPLE_EMAILS.values()]:
        assert "calendar.app.google" not in m.text + m.html, m.subject
    assert "The trial for Indigo Thread Co. ends on 15 Dec 2026." in EMAILS["7"].text
    assert "Your trial's data stays until 14 Jan 2027" in EMAILS["8"].text
    # the company is named in email 7 only (email 1 needs no name), never as a possessive
    assert [k for k, m in EMAILS.items() if "Indigo Thread" in m.text] == ["7"]
    assert "Co.'s" not in "".join(m.text for m in EMAILS.values())


def test_the_texts_name_no_company() -> None:
    from othor.mail.nurture_emails import TEXTS

    assert "Indigo Thread" not in repr(TEXTS)


def test_no_name_or_a_handle_is_just_hi() -> None:
    for name in (None, "", "uday.k", "uday_87"):
        f = Facts(company="Co", name=name, stop_url=STOP)
        assert nurture_email("1", f, to="a@b.example", settings=ST).text.startswith("Hi,\n\n")


# --- the sample track (owner, 13 Dec 2026; the approved texts in docs/plans/sample-signup.md) ---

from othor.mail.nurture_emails import SAMPLE_KEYS  # noqa: E402

SAMPLE_FACTS = Facts(
    company="Indigo Thread Co.",
    name="rahul",
    stop_url=STOP,
    end_date="12 Jan 2027",
    url="https://indigo-3f9a1c.othor.ai",
    tests="294",
    bill="2¢",
)
SAMPLE_EMAILS = {
    k: nurture_email(k, SAMPLE_FACTS, to="rahul@example.com", settings=ST) for k in SAMPLE_KEYS
}


def test_seven_sample_emails() -> None:
    assert list(SAMPLE_EMAILS) == ["S1", "S2", "S3", "S4", "S5", "S6", "S7"]


@pytest.mark.parametrize("key", SAMPLE_KEYS)
def test_sample_golden(key: str) -> None:
    msg = SAMPLE_EMAILS[key]
    got = f"Subject: {msg.subject}\n\n{msg.text}"
    path = GOLDEN / f"sample_{key}.txt"
    if os.environ.get("OTHOR_UPDATE_GOLDEN") == "1" or not path.exists():
        path.write_text(got)
    assert got == path.read_text(), f"{path.name} changed; review it, then OTHOR_UPDATE_GOLDEN=1"


@pytest.mark.parametrize("key", SAMPLE_KEYS)
def test_sample_emails_follow_the_same_rules(key: str) -> None:
    msg = SAMPLE_EMAILS[key]
    assert msg.images == () and msg.files == ()
    assert_twin(msg)
    assert msg.sender == "Asha Varma <founder@indigothread.example>" and msg.stream == "broadcast"
    assert msg.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    top = body(key, SAMPLE_FACTS, ST)
    assert top.startswith("Hi Rahul,\n\n") and top.endswith("\nhttps://othor.ai")
    head, foot = msg.text.split("\n--\n", 1)
    assert head.rstrip() == top
    assert STOP in foot and ST.nurture_postal_address in foot
    assert "signed up to explore a sample company on Othor AI." in foot
    assert ("Founder, Othor AI" in top) is (key == "S1")
    words = (msg.subject + " " + msg.text).lower()
    for bad in ("owner", "computed by code", "automated", "demo", "{"):
        assert bad not in words, bad


def test_sample_fills() -> None:
    subjects = [m.subject for m in SAMPLE_EMAILS.values()]
    assert subjects == [
        "Quick question",
        "Three things to look at in Indigo Thread Co.",
        "Othor AI, ChatGPT and Claude on the same data",
        "How sure is a finding?",
        "What it takes to see your own numbers",
        "Your sample closes on 12 Jan 2027",
        "One question about the sample",
    ]
    assert (
        "You're looking around Indigo Thread Co., a company we invented" in SAMPLE_EMAILS["S1"].text
    )
    assert "\nhttps://indigo-3f9a1c.othor.ai\n" in SAMPLE_EMAILS["S2"].text
    assert "the same Indigo Thread you've been exploring" in SAMPLE_EMAILS["S3"].text
    assert "Othor AI runs 294 statistical tests on the sample" in SAMPLE_EMAILS["S4"].text
    assert "costs about 2¢ a day in AI" in SAMPLE_EMAILS["S5"].text
    assert "reply with a day and time that suits you, and I'll walk you through it." in (
        SAMPLE_EMAILS["S5"].text
    )
    assert "Your copy of Indigo Thread Co. closes on 12 Jan 2027." in SAMPLE_EMAILS["S6"].text


def test_the_trial_track_changes_of_13_dec() -> None:
    """Emails 4 and 6b, one sentence each (owner, 13 Dec 2026); the others word for word."""
    assert (
        "The methods and the statistics behind every finding are on https://othor.ai/engineering"
        in EMAILS["4"].text
    )
    assert (
        "Meanwhile you can see a full week of briefs on our sample company, from the menu in "
        "Othor AI." in EMAILS["6b"].text
    )


def test_sunny_oaks_emails_name_sunny_oak() -> None:
    """S3's test was on Indigo Thread: for Sunny Oak it names the other sample company."""
    f = Facts(**{**SAMPLE_FACTS.__dict__, "company": "Sunny Oak Snacks",
                 "url": "https://sunnyoak-3f9a1c.othor.ai"})  # fmt: skip
    got = {k: nurture_email(k, f, to="jo@example.com", settings=ST) for k in SAMPLE_KEYS}
    assert "The company in that test is Indigo Thread, our other sample company." in got["S3"].text
    assert "Indigo" not in "".join(m.subject + m.text for k, m in got.items() if k != "S3")
    assert got["S2"].subject == "Three things to look at in Sunny Oak Snacks"


def test_the_postal_address_is_grey_and_not_linkable() -> None:
    """Owner, 15 Dec 2026: mail apps turned the address into a maps link in black; in the HTML
    twin it is a lighter grey, never a link, each digit followed by a zero-width non-joiner."""
    html = EMAILS["2"].html
    assert f'<span style="color:{POSTAL_GREY};text-decoration:none">' in html
    foot = html.split("unsubscribe</a>.<br><br>", 1)[1]  # a blank line before it
    assert "<a " not in foot
    assert "1&zwnj;0&zwnj;/1&zwnj;2&zwnj;" in foot
    assert "5&zwnj;6&zwnj;0&zwnj;0&zwnj;3&zwnj;4&zwnj;" in foot
    assert foot.replace("&zwnj;", "").count("Koramangala 1A Block") == 1


def test_the_phone_number_sits_below_the_full_name() -> None:
    """Owner, 15 Dec 2026: the sign-off gives the full name with the phone number right below it;
    both come from the install's settings (env on othor.ai), never from the code. The test names
    are invented (the real-names guard)."""
    from othor.mail.nurture_emails import body

    st = Settings(**{**ST.model_dump(), "nurture_phone": "+91 00000 00000"})
    f = Facts(company="Indigo Thread Co.", name="Uday", stop_url=STOP)
    assert body("2", f, st).endswith("Asha Varma\n+91 00000 00000\nhttps://othor.ai")
    assert body("1", f, st).endswith(
        "Asha Varma\n+91 00000 00000\nFounder, Othor AI\nhttps://othor.ai"
    )
    assert body("2", f, ST).endswith("Asha Varma\nhttps://othor.ai")  # no number set: none shown
    signed = Settings(**{**ST.model_dump(), "nurture_sign_name": "Asha R. Varma"})
    assert body("2", f, signed).endswith("Asha R. Varma\nhttps://othor.ai")  # the full name wins
