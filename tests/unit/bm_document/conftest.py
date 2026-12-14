# SPDX-License-Identifier: Apache-2.0
"""The sample company's hand-built Business Model (confirmed, version 1), with one open
suggestion and one open question, for the Business Model document's tests."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from othor.core.config import Settings
from othor.core.tenancy import tenant_scope
from othor.engine.models import Proposal
from othor.ontology.models import Question
from tests.unit.ontology.conftest import World, build, sample  # noqa: F401

TODAY = dt.date(2026, 11, 27)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=str(tmp_path / "data"))  # type: ignore[call-arg]


@pytest.fixture
def bm(session_factory, two_companies, sample) -> World:  # noqa: F811
    cid, other = two_companies
    build(session_factory, cid, sample)
    build(session_factory, other, sample)  # another company with the same Business Model
    with session_factory() as s, tenant_scope(cid):
        s.add(
            Proposal(
                kind="goal",
                text="Set a goal for orders: at least 1,400 a month",
                evidence={"line": "Orders stayed near 1,300 a month this year"},
                origin={"rule": "test"},
                fingerprint="goal:orders",
                status="open",
            )
        )
        s.add(
            Question(
                text="Do Coimbatore item codes ending in “-S” mean free samples?",
                why="Dispatches with such codes have no invoice",
                kind="other",
                fingerprint="q:samples",
                status="open",
            )
        )
        s.commit()
    return World(session_factory, cid)
