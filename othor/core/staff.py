# SPDX-License-Identifier: Apache-2.0
"""Othor AI's own people setting up a customer's Business Model (owner, 27 Nov 2026): what they
set up reads "Set up for you by Othor AI", not "Yours". Someone is staff when their email is at
the staff domain (`Settings.staff_domain`, othor.ai; empty = off) and the company isn't Othor's
own (its slug is the domain's name, or its website is at the domain)."""

from __future__ import annotations

from urllib.parse import urlparse

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.config import Settings
from othor.core.models import AppUser, Company

LEAD = "Set up for you by Othor AI"


def own_company(company: Company, domain: str) -> bool:
    d = domain.strip().lower().lstrip("@")
    if not d:
        return False
    if (company.slug or "").lower() == d.split(".")[0]:
        return True
    site = (company.website or "").strip().lower()
    if site:
        host = urlparse(site if "//" in site else f"//{site}").hostname or ""
        if host == d or host.endswith("." + d):
            return True
    return False


def actors(
    s: Session, settings: Settings | None = None, company: Company | None = None
) -> frozenset[str]:
    """The actor ids (user ids as text) of the staff, for this company: none in Othor's own
    company or with no staff domain. Cached on the session."""
    if settings is None:
        from othor.core.config import get_settings

        settings = get_settings()
    domain = (settings.staff_domain or "").strip().lower().lstrip("@")
    if company is None:
        from othor.core.tenancy import Repo, TenantScopeMissing, current_company_id

        try:
            cid = current_company_id()
        except TenantScopeMissing:
            cid = None
        if cid is not None:  # 0.43.3 (the page budget): the company read once per session
            company = s.info.get(("othor_staff_company", cid))
            if company is None:
                company = s.info[("othor_staff_company", cid)] = Repo(s).get(Company, cid)
    if not domain or company is None or own_company(company, domain):
        return frozenset()
    key = ("othor_staff_actors", company.id, domain)
    got = s.info.get(key)
    if got is None:
        ids = s.scalars(sa.select(AppUser.id).where(AppUser.email.like(f"%@{domain}"))).all()
        got = frozenset(str(i) for i in ids)
        s.info[key] = got
    return got
