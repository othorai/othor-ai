# SPDX-License-Identifier: Apache-2.0
"""#341 follow-up (owner, 8 Dec 2026): no run number in an email's plain copy; the run lives in
the app's provenance. The brief's footer, the run alerts' kickers and the dashboard email's
dateline say when, never "run #0005"."""

from __future__ import annotations

import re
from pathlib import Path

from othor.mail import messages

ROOT = Path(__file__).resolve().parents[3]


def test_the_brief_emails_footer_has_no_run_number() -> None:
    from types import SimpleNamespace

    m = SimpleNamespace(run_number=5, spec_version=2)
    text = messages.footer_text(m)  # type: ignore[arg-type]
    assert "#" not in text and "run" not in text.lower()
    # no rule copy either (owner, 8 Dec 2026): "Every number is computed …" is gone
    assert text == "spec v2 · replayable"
    assert messages.footer_text(SimpleNamespace(run_number=None, spec_version=None)) == ""  # type: ignore[arg-type]


def test_no_email_writes_a_run_number() -> None:
    for path in (
        ROOT / "othor" / "mail" / "alerts.py",
        ROOT / "othor" / "mail" / "messages.py",
        ROOT / "othor_ee" / "discover" / "dash_mail.py",
    ):
        if not path.exists():  # the core alone has no othor_ee
            continue
        src = path.read_text()
        assert not re.search(r"#\{[^}]*:04d\}|run_no\(", src), path.name


# the app's rules are never said in an email's plain copy (owner, 8 Dec 2026)
RULE_COPY = re.compile(
    r"computed from your sources|every number is computed|computed by code", re.I
)


def test_no_email_says_how_numbers_are_made() -> None:
    mail = ROOT / "othor" / "mail"
    for path in [mail / "messages.py", *sorted((mail / "templates").glob("*.*"))]:
        text = "\n".join(
            line
            for line in path.read_text().splitlines()
            if not line.lstrip().startswith(("#", "{#"))
        )
        assert not RULE_COPY.search(text), path.name


def test_a_footer_with_nothing_to_say_has_no_leading_separator() -> None:
    html = messages.env.from_string(
        '{% import "_email.html" as e %}{{ e.brief_footer("", "https://x/u") }}'
    ).render()
    assert '">· ' not in html and '"> · ' not in html and ">Unsubscribe<" in html


def test_the_big_picture_email_foot_has_no_run_number() -> None:
    """Its page keeps "Run #0002 · spec v2 · …" (provenance); the email shows `mail_footer`."""
    tpl = ROOT / "othor" / "mail" / "templates"
    for name in ("big_picture.html", "big_picture.txt"):
        src = (tpl / name).read_text()
        assert "r.mail_footer" in src and "r.footer" not in src, name
    view = (ROOT / "othor" / "web" / "big_picture_view.py").read_text()
    foot = view[view.index('"mail_footer"') :][:400]
    assert "Run #" not in foot


def test_the_brief_pdfs_page_footer_is_the_emails() -> None:
    """The PDF's every-page footer is the email's footer ("spec v3 · replayable"), never its own
    "Every number is computed … · run #0101" (100-night run, 8 Dec 2026)."""
    src = (ROOT / "othor" / "web" / "brief_pdf.py").read_text()
    assert '"footer": messages.footer_text(m)' in src
    page = (ROOT / "othor" / "web" / "pdf" / "brief.html").read_text()
    bottom = [ln for ln in page.splitlines() if "@bottom-left" in ln]
    assert bottom and all('content: "{{ footer }}"' in ln for ln in bottom), bottom
