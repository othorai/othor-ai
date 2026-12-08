# SPDX-License-Identifier: Apache-2.0
"""A company like the tester's, scanned and with its Business Model confirmed (0.43 tests)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import pytest
from sqlalchemy.orm import Session, sessionmaker

from othor.core.models import Company
from othor.core.tenancy import Repo, tenant_scope
from tests.unit.chat import tester


@dataclass
class Tester:
    sf: sessionmaker[Session]
    cid: uuid.UUID

    @contextmanager
    def session(self) -> Iterator[Session]:
        with self.sf() as s, tenant_scope(self.cid):
            yield s

    def company(self, s: Session) -> Company:
        c = Repo(s).get(Company, self.cid)
        assert c is not None
        return c


@pytest.fixture
def staples(session_factory, two_companies) -> Tester:  # type: ignore[no-untyped-def]
    cid, _ = two_companies
    with session_factory() as s, tenant_scope(cid):
        tester.build(s)
        s.commit()
    return Tester(session_factory, cid)
