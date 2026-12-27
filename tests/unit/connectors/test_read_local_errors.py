# SPDX-License-Identifier: Apache-2.0
"""Regression tests for local/DuckDB error handling in `othor.connectors.read.run` (issue #378)."""

from __future__ import annotations

import sys
import types
import uuid
from pathlib import Path
from typing import Any

import pytest

from othor.connectors.read import Unreachable, run


class _FakeCatalog:
    def __init__(self, source_name: str = "gsheets") -> None:
        self.sources = {source_name: (str(uuid.uuid4()), "gsheets")}
        self.tables: dict[str, Any] = {}


class _FakeCtx:
    class _Settings:
        def __init__(self, db_path: Path) -> None:
            self._db_path = db_path

        def analytics_path(self, _company_id: uuid.UUID) -> Path:
            return self._db_path

    def __init__(self, db_path: Path) -> None:
        self.settings = self._Settings(db_path)


def _install_fake_duckdb(monkeypatch: pytest.MonkeyPatch, connect_fn: Any) -> type[Exception]:
    class FakeDuckDBError(Exception):
        pass

    mod = types.ModuleType("duckdb")
    mod.Error = FakeDuckDBError  # type: ignore[attr-defined]
    mod.connect = connect_fn  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "duckdb", mod)
    return FakeDuckDBError


def test_local_connect_duckdb_error_raises_unreachable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    err_cls: type[Exception] | None = None

    def failing_connect(*_args: Any, **_kwargs: Any) -> Any:
        assert err_cls is not None
        raise err_cls("IO Error: Cannot open file /secret/path/company.duckdb")

    err_cls = _install_fake_duckdb(monkeypatch, failing_connect)
    with pytest.raises(Unreachable) as exc:
        run(_FakeCtx(tmp_path / "missing.duckdb"), uuid.uuid4(), _FakeCatalog(), "gsheets", "SELECT 1", {})
    assert "secret/path" not in str(exc.value)
    assert "local analytics store" in str(exc.value)


def test_local_execute_duckdb_error_raises_unreachable_and_closes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    closed = {"flag": False}
    err_cls: type[Exception] | None = None

    class FakeCon:
        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            assert err_cls is not None
            raise err_cls("Catalog Error: Table with name renamed_sheet does not exist!")

        def close(self) -> None:
            closed["flag"] = True

    err_cls = _install_fake_duckdb(monkeypatch, lambda *_a, **_kw: FakeCon())
    with pytest.raises(Unreachable) as exc:
        run(_FakeCtx(tmp_path / "db.duckdb"), uuid.uuid4(), _FakeCatalog(), "gsheets", "SELECT * FROM t", {})
    assert closed["flag"] is True
    assert "changed since the last scan" in str(exc.value)


def test_local_none_description_returns_empty_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    closed = {"flag": False}

    class FakeRel:
        description = None

        def fetchall(self) -> list[tuple[Any, ...]]:
            return []

    class FakeCon:
        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            return FakeRel()

        def close(self) -> None:
            closed["flag"] = True

    _install_fake_duckdb(monkeypatch, lambda *_a, **_kw: FakeCon())
    rows, names, _ms = run(
        _FakeCtx(tmp_path / "db.duckdb"), uuid.uuid4(), _FakeCatalog(), "gsheets", "SELECT 1", {}
    )
    assert closed["flag"] is True
    assert names == []
    assert rows == []
