# SPDX-License-Identifier: Apache-2.0
"""Unit tests for scripts/doctor.py (no Docker or live network/sockets required)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_doctor() -> ModuleType:
    spec = importlib.util.spec_from_file_location("doctor", ROOT / "scripts" / "doctor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["doctor"] = mod
    spec.loader.exec_module(mod)
    return mod


def _cp(
    stdout: str = "", stderr: str = "", returncode: int = 0
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def _mock_all_healthy(monkeypatch: pytest.MonkeyPatch, doctor: ModuleType) -> None:
    monkeypatch.setattr(doctor.shutil, "which", lambda cmd: f"/usr/local/bin/{cmd}")

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        exe = Path(args[0]).name
        rest = args[1:]
        if exe == "docker" and rest == ["version"]:
            return _cp(
                stdout=(
                    "Client:\n Version:           27.3.1\n\n"
                    "Server:\n Engine:\n  Version:          27.3.1\n"
                )
            )
        if exe == "docker" and rest == ["compose", "version"]:
            return _cp(stdout="Docker Compose version v2.29.7\n")
        if exe == "uv" and rest == ["--version"]:
            return _cp(stdout="uv 0.5.11\n")
        if exe == "make" and rest == ["--version"]:
            return _cp(stdout="GNU Make 4.3\n")
        raise AssertionError(f"Unexpected command: {args}")

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    mock_sock = MagicMock()
    mock_sock.__enter__.return_value = mock_sock
    mock_sock.__exit__.return_value = False
    monkeypatch.setattr(doctor.socket, "socket", lambda *_a, **_kw: mock_sock)


def test_doctor_all_checks_pass_on_macos(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    doctor = _load_doctor()
    _mock_all_healthy(monkeypatch, doctor)
    monkeypatch.setattr(doctor.sys, "platform", "darwin")
    monkeypatch.setattr(doctor.os, "environ", {})

    rc = doctor.main([])
    out = capsys.readouterr().out

    assert rc == 0
    assert "✓ Docker 27.3 · daemon answering · Compose v2" in out
    assert "✓ uv 0.5 · make 4.3" in out
    assert "✓ Ports 8000, 8026, 1026, 5442, 5443, 3307 free" in out
    assert "0 problems found." in out


def test_doctor_docker_daemon_not_answering(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    doctor = _load_doctor()
    _mock_all_healthy(monkeypatch, doctor)
    monkeypatch.setattr(doctor.sys, "platform", "darwin")
    monkeypatch.setattr(doctor.os, "environ", {})

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        exe = Path(args[0]).name
        if exe == "docker" and args[1:] == ["version"]:
            return _cp(
                stdout="Client:\n Version:           27.3.1\n",
                stderr="Cannot connect to the Docker daemon",
                returncode=1,
            )
        if exe == "uv":
            return _cp(stdout="uv 0.5.11\n")
        if exe == "make":
            return _cp(stdout="GNU Make 4.3\n")
        raise AssertionError(f"Unexpected command: {args}")

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    rc = doctor.main([])
    out = capsys.readouterr().out

    assert rc == 1
    assert "✗ Docker 27.3 · daemon not answering." in out
    assert "1 problem found." in out


def test_doctor_docker_missing_and_compose_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    doctor = _load_doctor()
    monkeypatch.setattr(doctor.shutil, "which", lambda _cmd: None)
    assert doctor.check_docker() == doctor.CheckResult(
        ok=False,
        message=(
            "Docker is not installed. Install Docker Desktop (or Docker Engine with Compose v2), "
            "and on Windows turn on WSL integration (Settings › Resources › WSL integration)."
        ),
    )

    monkeypatch.setattr(doctor.shutil, "which", lambda cmd: f"/usr/bin/{cmd}")

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if args[1:] == ["version"]:
            return _cp(stdout="Client:\n Version: 27.3.0\nServer:\n Version: 27.3.0\n")
        return _cp(stderr="docker: 'compose' is not a docker command.", returncode=1)

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)
    res = doctor.check_docker()
    assert not res.ok
    assert "Compose v2 missing" in res.message


def test_doctor_missing_uv_and_make(monkeypatch: pytest.MonkeyPatch) -> None:
    doctor = _load_doctor()
    monkeypatch.setattr(doctor.shutil, "which", lambda _cmd: None)

    results = doctor.check_tools()
    assert len(results) == 2
    assert all(not r.ok for r in results)
    assert "uv is not installed" in results[0].message
    assert "make is not installed" in results[1].message


def test_doctor_wsl1_vs_wsl2_and_native_windows() -> None:
    doctor = _load_doctor()

    wsl1 = doctor.check_wsl(
        platform="linux",
        proc_version="Linux version 4.4.0-19041-Microsoft (Microsoft@Microsoft.com)",
        env={"WSL_DISTRO_NAME": "Ubuntu"},
    )
    assert wsl1 is not None
    assert not wsl1.ok
    expected_wsl1 = "Running in WSL 1. Convert it in PowerShell:\n    wsl --set-version <distro> 2"
    assert expected_wsl1 in wsl1.message
    wsl2 = doctor.check_wsl(
        platform="linux",
        proc_version="Linux version 5.15.167.4-microsoft-standard-WSL2 (root@build)",
        env={"WSL_DISTRO_NAME": "Ubuntu"},
    )
    assert wsl2 == doctor.CheckResult(ok=True, message="Windows WSL 2")

    native_linux = doctor.check_wsl(
        platform="linux",
        proc_version="Linux version 6.8.0-45-generic (buildd@lcy02)",
        env={},
    )
    assert native_linux is None

    win32 = doctor.check_wsl(platform="win32", proc_version="", env={})
    assert win32 is not None
    assert not win32.ok
    assert "wsl --set-version <distro> 2" in win32.message


def test_doctor_ports_taken_and_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    doctor = _load_doctor()

    taken_ports = {8000, 5442}

    class FakeSocket:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def __enter__(self) -> FakeSocket:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

        def bind(self, addr: tuple[str, int]) -> None:
            if addr[1] in taken_ports:
                raise OSError("Address already in use")

    monkeypatch.setattr(doctor.socket, "socket", FakeSocket)

    default_res = doctor.check_ports(env={})
    assert len(default_res) == 2
    assert (
        default_res[0].message
        == "Port 8000 is taken. Free it, or run:\n    OTHOR_APP_PORT=8080 make demo"
    )
    assert (
        default_res[1].message
        == "Port 5442 is taken. Free it, or run:\n    OTHOR_META_DB_PORT=5542 make demo"
    )

    override_res = doctor.check_ports(env={"OTHOR_APP_PORT": "8090", "OTHOR_META_DB_PORT": "5490"})
    assert override_res == [
        doctor.CheckResult(ok=True, message="Ports 8090, 8026, 1026, 5490, 5443, 3307 free")
    ]

    taken_ports.add(8090)
    override_taken_res = doctor.check_ports(
        env={"OTHOR_APP_PORT": "8090", "OTHOR_META_DB_PORT": "5490"}
    )
    assert len(override_taken_res) == 1
    assert "Port 8090 is taken." in override_taken_res[0].message
    assert "OTHOR_APP_PORT=8080 make demo" in override_taken_res[0].message


def test_doctor_cli_reports_multiple_problems(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    doctor = _load_doctor()
    _mock_all_healthy(monkeypatch, doctor)
    monkeypatch.setattr(doctor.sys, "platform", "linux")
    monkeypatch.setattr(
        doctor,
        "_read_proc_version",
        lambda: "Linux version 4.4.0-19041-Microsoft (Microsoft@Microsoft.com)",
    )
    monkeypatch.setattr(doctor.os, "environ", {"WSL_DISTRO_NAME": "Ubuntu"})

    class Busy8000Socket:
        def __enter__(self) -> Busy8000Socket:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

        def bind(self, addr: tuple[str, int]) -> None:
            if addr[1] == 8000:
                raise OSError("busy")

    monkeypatch.setattr(doctor.socket, "socket", lambda *_a, **_kw: Busy8000Socket())

    rc = doctor.main([])
    out = capsys.readouterr().out

    assert rc == 1
    assert "✓ Docker 27.3 · daemon answering · Compose v2" in out
    assert "✓ uv 0.5 · make 4.3" in out
    assert "✗ Running in WSL 1. Convert it in PowerShell:\n    wsl --set-version <distro> 2" in out
    assert "✗ Port 8000 is taken. Free it, or run:\n    OTHOR_APP_PORT=8080 make demo" in out
    assert "2 problems found." in out
