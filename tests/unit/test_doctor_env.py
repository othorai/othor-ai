# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_doctor_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "doctor.py"
    spec = importlib.util.spec_from_file_location("doctor", path)
    assert spec is not None and spec.loader is not None
    import sys

    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_load_dotenv_reads_ports_and_ignores_comments(tmp_path: Path) -> None:
    doctor = _load_doctor_module()
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\n\nOTHOR_APP_PORT=18080\nexport OTHOR_MAILPIT_PORT="18026"\n',
        encoding="utf-8",
    )

    parsed = doctor.load_dotenv(env_file)
    assert parsed["OTHOR_APP_PORT"] == "18080"
    assert parsed["OTHOR_MAILPIT_PORT"] == "18026"


def test_check_port_uses_dotenv_and_env_overrides_dotenv(monkeypatch) -> None:
    doctor = _load_doctor_module()
    monkeypatch.setattr(doctor, "port_free", lambda _port: True)

    taken_from_env_file: set[int] = set()
    from_env_file = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        taken_from_env_file,
        dotenv_values={"OTHOR_APP_PORT": "18080"},
        environ={},
    )
    assert from_env_file.ok is True
    assert "Port 18080 (OTHOR_APP_PORT)" in from_env_file.found

    taken_from_shell: set[int] = set()
    from_shell = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        taken_from_shell,
        dotenv_values={"OTHOR_APP_PORT": "18080"},
        environ={"OTHOR_APP_PORT": "19090"},
    )
    assert from_shell.ok is True
    assert "Port 19090 (OTHOR_APP_PORT)" in from_shell.found
