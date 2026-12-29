# SPDX-License-Identifier: Apache-2.0
"""#260: a Postgres database encoded SQL_ASCII (Ubuntu's apt cluster, locale C) hands psycopg
bytes for text, and SQLAlchemy's first-connect version check fails on them with a TypeError.
Both the metadata DB and a Postgres source connect asking for UTF-8 text."""

from __future__ import annotations

from typing import Any

import pytest
import sqlalchemy as sa

from othor.connectors.sql import engine as src
from othor.core.db import make_engine


def _params(eng: sa.Engine) -> dict[str, Any]:
    """The connection parameters psycopg would get, without connecting."""
    seen: dict[str, Any] = {}

    @sa.event.listens_for(eng, "do_connect")
    def _grab(_d: Any, _rec: Any, _cargs: Any, cparams: dict[str, Any]) -> None:
        seen.update(cparams)
        raise RuntimeError("stop before the network")

    with pytest.raises(Exception, match="stop before the network"):
        eng.connect()
    return seen


def test_the_metadata_db_reads_text_as_utf8() -> None:
    eng = make_engine("postgresql+psycopg://othor:x@127.0.0.1:1/othor")
    assert _params(eng)["client_encoding"] == "utf8"


def test_a_caller_s_own_connect_args_are_kept() -> None:
    eng = make_engine(
        "postgresql+psycopg://othor:x@127.0.0.1:1/othor", connect_args={"connect_timeout": 3}
    )
    p = _params(eng)
    assert p["client_encoding"] == "utf8" and p["connect_timeout"] == 3


def test_a_postgres_source_reads_text_as_utf8() -> None:
    c = src.SqlCreds("postgresql", "127.0.0.1", 1, "erp", "ro", "x", ssl="disable")
    assert _params(src.make_engine(c))["client_encoding"] == "utf8"


def test_sqlite_is_unchanged() -> None:
    eng = make_engine("sqlite://")
    with eng.connect() as conn:
        assert conn.execute(sa.text("select 1")).scalar() == 1
