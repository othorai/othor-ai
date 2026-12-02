# SPDX-License-Identifier: Apache-2.0

"""Tests for .env port overrides in scripts/doctor.py."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_doctor():
    spec = importlib.util.spec_from_file_location("doctor_env_test", ROOT / "scripts" / "doctor.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def doctor(tmp_path, monkeypatch):
    module = load_doctor()
    monkeypatch.setattr(module, "ENV_FILE", tmp_path / ".env")
    for variable, _, _ in module.PORTS:
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(module, "port_free", lambda port: True)
    return module


def checked_ports(module):
    checked = []
    module.port_free = lambda port: checked.append(port) or True
    module.checks()
    return checked


def test_reads_port_overrides_from_env_file(doctor):
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\nOTHOR_ERP_DB_PORT=3310\n")

    assert checked_ports(doctor) == [9000, 8026, 1026, 5442, 5443, 3310]


def test_environment_variables_take_priority(doctor, monkeypatch):
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n")
    monkeypatch.setenv("OTHOR_APP_PORT", "9100")

    assert checked_ports(doctor)[0] == 9100


def test_reads_comments_and_quoted_values(doctor):
    doctor.ENV_FILE.write_text(
        "# Port settings\nOTHOR_APP_PORT='9001'\nexport OTHOR_ERP_DB_PORT=\"3311\"\n"
    )

    ports = checked_ports(doctor)
    assert ports[0] == 9001
    assert ports[-1] == 3311


def test_missing_env_file_uses_defaults(doctor):
    assert checked_ports(doctor) == [8000, 8026, 1026, 5442, 5443, 3307]


def test_invalid_env_port_is_rejected(doctor):
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=not-a-port\n")

    results = doctor.checks()
    app_result = next(result for result in results if "OTHOR_APP_PORT" in result.found)

    assert not app_result.ok
    assert "isn't a port number" in app_result.found


def test_duplicate_env_ports_are_rejected(doctor):
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9000\n")

    results = doctor.checks()
    duplicates = [result for result in results if "is set twice" in result.found]

    assert len(duplicates) == 1


def test_reading_env_does_not_modify_process_environment(doctor):
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n")

    before = os.environ.get("OTHOR_APP_PORT")
    doctor.checks()

    assert os.environ.get("OTHOR_APP_PORT") == before
