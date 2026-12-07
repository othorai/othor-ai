# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts import doctor


def test_read_env_file_ignores_comments_and_blank_lines(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# Comment",
                "",
                "OTHOR_APP_PORT=8080 # application port",
                "OTHOR_MAILPIT_PORT='8027'",
                'OTHOR_SMTP_PORT="1027"',
                "export OTHOR_META_DB_PORT=5444",
                "OTHER_SETTING=value",
            ]
        ),
        encoding="utf-8",
    )

    values = doctor.read_env_file(env_file)

    assert values == {
        "OTHOR_APP_PORT": "8080",
        "OTHOR_MAILPIT_PORT": "8027",
        "OTHOR_SMTP_PORT": "1027",
        "OTHOR_META_DB_PORT": "5444",
        "OTHER_SETTING": "value",
    }


def test_read_env_file_missing_file_returns_empty_dict(tmp_path: Path) -> None:
    assert doctor.read_env_file(tmp_path / ".env") == {}


def test_check_port_uses_env_file_when_shell_variable_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OTHOR_APP_PORT", raising=False)
    monkeypatch.setattr(doctor, "port_free", lambda _port: True)

    result = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        set(),
        {"OTHOR_APP_PORT": "8080"},
    )

    assert result.ok
    assert result.found == "Port 8080 (OTHOR_APP_PORT) free for the app"


def test_check_port_shell_environment_overrides_env_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", "9000")
    monkeypatch.setattr(doctor, "port_free", lambda _port: True)

    result = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        set(),
        {"OTHOR_APP_PORT": "8080"},
    )

    assert result.ok
    assert "Port 9000" in result.found


def test_check_port_uses_default_when_no_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OTHOR_APP_PORT", raising=False)
    monkeypatch.setattr(doctor, "port_free", lambda _port: True)

    result = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        set(),
        {},
    )

    assert result.ok
    assert "Port 8000" in result.found


@pytest.mark.parametrize("invalid_value", ["hello", "0", "65536", "-1"])
def test_check_port_rejects_invalid_values_from_env_file(
    monkeypatch: pytest.MonkeyPatch,
    invalid_value: str,
) -> None:
    monkeypatch.delenv("OTHOR_APP_PORT", raising=False)

    result = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        set(),
        {"OTHOR_APP_PORT": invalid_value},
    )

    assert not result.ok
    assert "isn't a port number" in result.found


def test_check_port_treats_blank_env_value_as_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OTHOR_APP_PORT", raising=False)
    monkeypatch.setattr(doctor, "port_free", lambda _port: True)

    result = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        set(),
        {"OTHOR_APP_PORT": ""},
    )

    assert result.ok
    assert "Port 8000" in result.found


def test_check_port_detects_duplicate_ports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OTHOR_APP_PORT", raising=False)

    result = doctor.check_port(
        "OTHOR_APP_PORT",
        8000,
        "the app",
        {8000},
        {"OTHOR_APP_PORT": "8000"},
    )

    assert not result.ok
    assert "is set twice" in result.found


def test_checks_use_all_six_dotenv_port_overrides(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    overrides = {
        "OTHOR_APP_PORT": 18000,
        "OTHOR_MAILPIT_PORT": 18001,
        "OTHOR_SMTP_PORT": 18002,
        "OTHOR_META_DB_PORT": 18003,
        "OTHOR_SALES_DW_PORT": 18004,
        "OTHOR_ERP_DB_PORT": 18005,
    }
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(f"{name}={port}" for name, port in overrides.items()),
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    for name, _, _ in doctor.PORTS:
        monkeypatch.delenv(name, raising=False)

    # Mock platform, installed tools, subprocess commands and socket checks.
    monkeypatch.setattr(doctor, "wsl_kind", lambda: "")
    monkeypatch.setattr(doctor.shutil, "which", lambda _name: "/usr/bin/tool")
    monkeypatch.setattr(doctor, "port_free", lambda _port: True)

    def fake_subprocess_run(
        command: list[str],
        **_kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        if command == ["docker", "version"]:
            stdout = (
                "Client:\n Version: 27.3.1\n"
                "Server:\n Engine:\n  Version: 27.3.1\n"
            )
        elif command == ["docker", "compose", "version", "--short"]:
            stdout = "2.30.0"
        elif command == ["uv", "--version"]:
            stdout = "uv 0.5.0"
        else:
            stdout = "GNU Make 4.3"

        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=stdout,
            stderr="",
        )

    monkeypatch.setattr(doctor.subprocess, "run", fake_subprocess_run)

    results = doctor.checks()
    output = "\n".join(result.found for result in results)

    for name, port in overrides.items():
        assert f"Port {port} ({name})" in output