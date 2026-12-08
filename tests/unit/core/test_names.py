# SPDX-License-Identifier: Apache-2.0
"""A name may not look like a web address (security report, 2 Dec 2026): mail apps turn such text
into a link in an invitation or a sign-in code email."""

import pytest

from othor.core.names import looks_like_link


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
