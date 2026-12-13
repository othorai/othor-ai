# SPDX-License-Identifier: Apache-2.0
"""A name may not look like a web address (security report, 2 Dec 2026): mail apps turn such text
into a link in an invitation or a sign-in code email."""

import pytest

from othor.core.names import NO_SYMBOLS, NOT_A_LINK, TOO_LONG, looks_like_link, name_problem


@pytest.mark.parametrize(
    "text",
    [
        "Indigo Thread Co.",
        "J. P. Rao",
        "A.Sharma",
        "Coastal Foodstuff Trading Co LLC",
        "Gulf Harbour General Trading LLC",
        "St. John's Bakery",
        "Ravi Menon",
        "Malabar Coast Trading LLP",
    ],
)
def test_a_name_is_a_name(text: str) -> None:
    assert not looks_like_link(text)


@pytest.mark.parametrize(
    "text",
    [
        "https://evil.example",
        "Visit www.prize-claim.net now",
        "claim-your-prize.com",
        "Acme (acme.ai)",
        "someone@example.com",
        "<a href=x>Acme</a>",
        "PAY.ME",
    ],
)
def test_a_web_address_is_refused(text: str) -> None:
    assert looks_like_link(text)


def test_name_problem_refuses_spam_names() -> None:  # #375
    assert name_problem("Indigo Thread Co.") is None
    assert name_problem("Zoë Ångström-Nair") is None
    assert name_problem("श्री गणेश ट्रेडर्स") is None
    assert name_problem("🚀100k TL bonus 🚀") == NO_SYMBOLS
    assert name_problem("Acme ✅") == NO_SYMBOLS
    assert name_problem("giris yap t.ly/AsSs6") == NOT_A_LINK
    assert name_problem("x" * 80) is None
    assert name_problem("x" * 81) == TOO_LONG
