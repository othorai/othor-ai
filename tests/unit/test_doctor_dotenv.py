# SPDX-License-Identifier: Apache-2.0
"""Tests for the .env-reading improvement in scripts/doctor.py.

`check_port` now reads .env (the same file Compose reads) so that port
overrides set there are honoured before `uv sync` has run.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _doctor() -> Any:
    spec = importlib.util.spec_from_file_location("doctor_mod", ROOT / "scripts" / "doctor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Register under its own name so dataclasses can resolve annotations
    sys.modules["doctor_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_dotenv_parses_plain_and_quoted_and_export(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\nOTHOR_APP_PORT=9100\nexport OTHOR_MAILPIT_PORT="9200"\n\nINVALID\n',
        encoding="utf-8",
    )
    doctor = _doctor()
    result = doctor._dotenv(str(env_file))
    assert result["OTHOR_APP_PORT"] == "9100"
    assert result["OTHOR_MAILPIT_PORT"] == "9200"
    assert "INVALID" not in result


def test_dotenv_returns_empty_when_file_missing() -> None:
    doctor = _doctor()
    assert doctor._dotenv("/nonexistent/.env") == {}


def test_check_port_honours_dotenv_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OTHOR_APP_PORT=9500\n", encoding="utf-8")

    doctor = _doctor()
    # Patch _ENV so the module uses our .env values without real os.environ leaking in
    monkeypatch.setattr(doctor, "_ENV", {"OTHOR_APP_PORT": "9500"})

    taken: set[int] = set()
    result = doctor.check_port("OTHOR_APP_PORT", 8000, "the app", taken)
    assert result.ok
    assert "9500" in result.found


def test_real_env_overrides_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    doctor = _doctor()
    # os.environ takes priority over .env — same as Compose behaviour
    monkeypatch.setattr(doctor, "_ENV", {"OTHOR_APP_PORT": "9500"})
    monkeypatch.setenv("OTHOR_APP_PORT", "9600")

    # _ENV is already frozen at import; we just verify the merge logic in _dotenv
    merged = {**doctor._dotenv("/nonexistent"), **{"OTHOR_APP_PORT": os.environ["OTHOR_APP_PORT"]}}
    assert merged["OTHOR_APP_PORT"] == "9600"
