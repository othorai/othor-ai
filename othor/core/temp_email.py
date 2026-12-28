# SPDX-License-Identifier: Apache-2.0
"""Temporary (throwaway) email services, refused at sign-up on othor.ai only (owner, 25 Dec 2026):
a new address from one is a new free trial. The names are a public list kept in
`temp_email_domains.txt`, their subdomains too; new services appear all the time, so refresh it
now and then. A self-hosted install and an invited person are never refused."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

LIST = Path(__file__).with_name("temp_email_domains.txt")


@lru_cache(maxsize=1)
def domains() -> frozenset[str]:
    lines = LIST.read_text(encoding="utf-8").splitlines()
    return frozenset(x.strip() for x in lines if x.strip() and not x.startswith("#"))


def is_temporary(email: str) -> bool:
    """The address is at a known temporary service, or at a subdomain of one."""
    parts = email.rsplit("@", 1)[-1].strip().strip(".").lower().split(".")
    return any(".".join(parts[i:]) in domains() for i in range(len(parts) - 1))
