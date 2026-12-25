# SPDX-License-Identifier: Apache-2.0
"""The list of temporary email services: it knows the common ones and their subdomains, and no
ordinary provider is ever on it (a refresh that adds one fails here)."""

from __future__ import annotations

import pytest

from othor.core.temp_email import domains, is_temporary

ORDINARY = [
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "msn.com",
    "yahoo.com",
    "yahoo.in",
    "yahoo.co.in",
    "yahoo.co.uk",
    "ymail.com",
    "rocketmail.com",
    "icloud.com",
    "me.com",
    "mac.com",
    "aol.com",
    "proton.me",
    "protonmail.com",
    "pm.me",
    "zoho.com",
    "zoho.in",
    "zohomail.in",
    "zohomail.com",
    "rediffmail.com",
    "gmx.com",
    "gmx.de",
    "gmx.net",
    "web.de",
    "mail.com",
    "yandex.com",
    "fastmail.com",
    "hey.com",
    "tutanota.com",
    "tuta.com",
    "qq.com",
    "163.com",
    "126.com",
    "naver.com",
    "orange.fr",
    "free.fr",
    "laposte.net",
    "t-online.de",
    "comcast.net",
    "btinternet.com",
    "sify.com",
    "vsnl.net",
    "duck.com",
    "mozmail.com",
    "othor.ai",
    "co.in",
    "co.uk",
    "com.au",
    "com.br",
]


@pytest.mark.parametrize(
    "address", ["a@mailinator.com", "a@x.yopmail.com", "A@Konceptuel.com", "a@guerrillamail.com"]
)
def test_a_temporary_service_is_known(address: str) -> None:
    assert is_temporary(address)


def test_no_ordinary_provider_is_on_the_list() -> None:
    assert len(domains()) > 10_000
    assert [d for d in ORDINARY if is_temporary(f"asha@{d}")] == []
    assert not is_temporary("asha@acme-mills.example") and not is_temporary("asha")
