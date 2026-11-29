from __future__ import annotations

import socket
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from scripts import doctor


def _completed(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


# --- Docker checks ---


def test_check_docker_ok() -> None:
    docker_version_out = (
        "Client: Docker Engine - Community\n"
        " Version:           27.3.1\n"
        "Server: Docker Desktop 4.35.0\n"
        " Engine:\n"
        "  Version:          27.3.1\n"
    )
    compose_out = "Docker Compose version v2.29.7"

    with patch("subprocess.run", side_effect=[_completed(0, docker_version_out), _completed(0, compose_out)]):
        res = doctor.check_docker()

    assert res.ok is True
    assert res.message == "Docker 27.3 · daemon answering · Compose v2"


def test_check_docker_not_installed() -> None:
    with patch("subprocess.run", side_effect=FileNotFoundError):
        res = doctor.check_docker()

    assert res.ok is False
    assert "not installed" in res.message
    assert res.fix is not None


def test_check_docker_daemon_not_answering() -> None:
    client_only = "Client: Docker Engine\n Version: 27.3.1\nCannot connect to the Docker daemon."
    with patch("subprocess.run", return_value=_completed(1, client_only)):
        res = doctor.check_docker()

    assert res.ok is False
    assert "daemon is not answering" in res.message
    assert res.fix is not None


def test_check_docker_missing_compose_v2() -> None:
    docker_version_out = "Client:\n Version: 27.3.1\nServer:\n Version: 27.3.1\n"
    with patch("subprocess.run", side_effect=[_completed(0, docker_version_out), _completed(1, "unknown command")]):
        res = doctor.check_docker()

    assert res.ok is False
    assert "Compose v2" in res.message
    assert res.fix is not None


# --- uv & make checks ---


def test_check_tools_both_ok() -> None:
    with patch(
        "subprocess.run",
        side_effect=[_completed(0, "uv 0.5.11"), _completed(0, "GNU Make 4.3\nBuilt for x86_64")],
    ):
        results = doctor.check_tools()

    assert len(results) == 1
    assert results[0].ok is True
    assert results[0].message == "uv 0.5 · make 4.3"


def test_check_tools_missing_uv() -> None:
    with patch(
        "subprocess.run",
        side_effect=[FileNotFoundError, _completed(0, "GNU Make 4.3")],
    ):
        results = doctor.check_tools()

    assert any(not r.ok and "uv" in r.message and r.fix for r in results)
    assert any(r.ok and "make 4.3" in r.message for r in results)


# --- WSL checks ---


def test_check_wsl_native_linux_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor.sys, "platform", "linux")
    monkeypatch.delenv("WSL_DISTRO_NAME", raising=False)
    monkeypatch.delenv("WSL_INTEROP", raising=False)
    monkeypatch.setattr(doctor.platform, "release", lambda: "6.8.0-generic")
    monkeypatch.setattr(doctor, "_read_proc_version", lambda: "Linux version 6.8.0-generic")

    assert doctor.check_wsl() is None


def test_check_wsl1_fails_with_conversion_command(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor.sys, "platform", "linux")
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    monkeypatch.delenv("WSL_INTEROP", raising=False)
    monkeypatch.setattr(doctor.platform, "release", lambda: "4.4.0-19041-Microsoft")
    monkeypatch.setattr(doctor, "_read_proc_version", lambda: "Linux version 4.4.0-19041-Microsoft")

    res = doctor.check_wsl()
    assert res is not None
    assert res.ok is False
    assert "WSL 1" in res.message
    assert res.fix == "wsl --set-version Ubuntu 2"


def test_check_wsl2_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor.sys, "platform", "linux")
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    monkeypatch.setenv("WSL_INTEROP", "/run/WSL/123_interop")
    monkeypatch.setattr(doctor.platform, "release", lambda: "5.15.153.1-microsoft-standard-WSL2")
    monkeypatch.setattr(doctor, "_read_proc_version", lambda: "Linux version 5.15.153.1-microsoft-standard-WSL2")

    res = doctor.check_wsl()
    assert res is not None
    assert res.ok is True


# --- Port checks ---


def test_check_ports_all_free() -> None:
    mock_sock = MagicMock()
    mock_sock.__enter__.return_value = mock_sock

    with patch("socket.socket", return_value=mock_sock):
        results = doctor.check_ports(env={})

    assert len(results) == 1
    assert results[0].ok is True
    assert "8000, 8026, 1026, 5442, 5443, 3307" in results[0].message


def test_check_ports_taken_and_env_override() -> None:
    def fake_bind(addr: tuple[str, int]) -> None:
        _, port = addr
        if port == 9000:
            raise OSError("Address already in use")

    mock_sock = MagicMock()
    mock_sock.__enter__.return_value = mock_sock
    mock_sock.bind.side_effect = fake_bind

    with patch("socket.socket", return_value=mock_sock):
        results = doctor.check_ports(env={"OTHOR_APP_PORT": "9000"})

    assert len(results) == 1
    assert results[0].ok is False
    assert "Port 9000 is taken" in results[0].message
    assert results[0].fix == "OTHOR_APP_PORT=8080 make demo"


# --- Exit code & formatting ---


def test_main_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    with patch.object(doctor, "run_checks", return_value=[doctor.CheckResult(True, "All good")]):
        assert doctor.main() == 0
    assert "✓ All good" in capsys.readouterr().out

    failing = [
        doctor.CheckResult(False, "Running in WSL 1. Convert it in PowerShell:", "wsl --set-version <distro> 2"),
        doctor.CheckResult(False, "Port 8000 is taken. Free it, or run:", "OTHOR_APP_PORT=8080 make demo"),
    ]
    with patch.object(doctor, "run_checks", return_value=failing):
        assert doctor.main() == 1
    out = capsys.readouterr().out
    assert "2 problems found." in out
    assert "    OTHOR_APP_PORT=8080 make demo" in out
