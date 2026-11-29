# SPDX-License-Identifier: Apache-2.0
"""Unit tests for scripts/doctor.py (no Docker or network calls)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _doctor() -> Any:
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


def test_check_docker_ok() -> None:
    doc = _doctor()

    def fake_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd == ["docker", "version"]:
            return _cp(stdout="Client:\n Version: 27.3.1\n\nServer:\n Version: 27.3.1\n")
        if cmd == ["docker", "compose", "version"]:
            return _cp(stdout="Docker Compose version v2.29.7\n")
        raise AssertionError(cmd)

    res = doc.check_docker(which=lambda name: f"/usr/bin/{name}", run_cmd=fake_run)
    assert len(res) == 1
    assert res[0].ok is True
    assert "Docker 27.3.1" in res[0].message
    assert "Compose v2" in res[0].message


def test_check_docker_missing() -> None:
    doc = _doctor()
    res = doc.check_docker(which=lambda _name: None)
    assert len(res) == 1
    assert res[0].ok is False
    assert "not installed" in res[0].message


def test_check_docker_no_server_section() -> None:
    doc = _doctor()
    res = doc.check_docker(
        which=lambda name: f"/usr/bin/{name}",
        run_cmd=lambda _cmd: _cp(
            stdout="Client:\n Version: 27.3.1\n", stderr="daemon not running", returncode=1
        ),
    )
    assert len(res) == 1
    assert res[0].ok is False
    assert "Server" in res[0].message


def test_check_docker_compose_v5_ok_and_v1_rejected() -> None:
    doc = _doctor()

    def fake_run_v5(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd == ["docker", "version"]:
            return _cp(stdout="Client:\n Version: 29.8.1\n\nServer:\n Version: 29.8.1\n")
        return _cp(stdout="Docker Compose version v5.5.1\n")

    res_v5 = doc.check_docker(which=lambda name: f"/usr/bin/{name}", run_cmd=fake_run_v5)
    assert len(res_v5) == 1 and res_v5[0].ok is True
    assert "Compose v5" in res_v5[0].message

    def fake_run_v1(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd == ["docker", "version"]:
            return _cp(stdout="Client:\n Version: 20.10.0\n\nServer:\n Version: 20.10.0\n")
        return _cp(stdout="Docker Compose version v1.29.2\n")

    res_v1 = doc.check_docker(which=lambda name: f"/usr/bin/{name}", run_cmd=fake_run_v1)
    assert len(res_v1) == 1 and res_v1[0].ok is False


def test_check_docker_no_compose_v2() -> None:
    doc = _doctor()

    def fake_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd == ["docker", "version"]:
            return _cp(stdout="Client:\n Version: 27.3.1\nServer:\n Version: 27.3.1\n")
        return _cp(stdout="", stderr="docker: 'compose' is not a docker command.", returncode=1)

    res = doc.check_docker(which=lambda name: f"/usr/bin/{name}", run_cmd=fake_run)
    assert len(res) == 1
    assert res[0].ok is False
    assert "Compose v2" in res[0].message


def test_check_tools_ok_and_missing() -> None:
    doc = _doctor()

    def fake_run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd == ["uv", "--version"]:
            return _cp(stdout="uv 0.5.11\n")
        if cmd == ["make", "--version"]:
            return _cp(stdout="GNU Make 4.3\n")
        raise AssertionError(cmd)

    ok_res = doc.check_tools(which=lambda name: f"/usr/bin/{name}", run_cmd=fake_run)
    assert len(ok_res) == 1
    assert ok_res[0].ok is True
    assert "uv 0.5.11" in ok_res[0].message
    assert "make 4.3" in ok_res[0].message

    missing_make = doc.check_tools(
        which=lambda name: "/usr/bin/uv" if name == "uv" else None,
        run_cmd=fake_run,
    )
    assert [r.ok for r in missing_make] == [True, False]
    assert "sudo apt install make" in missing_make[1].message

    missing_uv = doc.check_tools(
        which=lambda name: "/usr/bin/make" if name == "make" else None,
        run_cmd=fake_run,
    )
    assert [r.ok for r in missing_uv] == [False, True]
    assert "docs.astral.sh/uv" in missing_uv[0].message


def test_check_wsl_variants() -> None:
    doc = _doctor()

    win = doc.check_wsl(platform_name="win32")
    assert len(win) == 1 and not win[0].ok
    assert "WSL 2" in win[0].message

    wsl1 = doc.check_wsl(
        platform_name="linux",
        proc_version="Linux version 4.4.0-19041-Microsoft (Microsoft@Microsoft.com)",
        env={"WSL_DISTRO_NAME": "Ubuntu"},
    )
    assert len(wsl1) == 1 and not wsl1[0].ok
    assert "wsl --set-version <distro> 2" in wsl1[0].message

    wsl2 = doc.check_wsl(
        platform_name="linux",
        proc_version="Linux version 5.15.153.1-microsoft-standard-WSL2",
        env={"WSL_DISTRO_NAME": "Ubuntu"},
    )
    assert len(wsl2) == 1 and wsl2[0].ok

    assert (
        doc.check_wsl(platform_name="linux", proc_version="Linux version 6.8.0-generic", env={})
        == []
    )
    assert doc.check_wsl(platform_name="darwin") == []


def test_check_ports_defaults_and_overrides() -> None:
    doc = _doctor()

    checked: list[int] = []

    def all_free(port: int) -> bool:
        checked.append(port)
        return True

    res = doc.check_ports(env={}, port_free=all_free)
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]
    assert len(res) == 1 and res[0].ok

    checked.clear()
    env = {
        "OTHOR_APP_PORT": "9000",
        "OTHOR_MAILPIT_PORT": "9026",
        "OTHOR_SMTP_PORT": "2026",
        "OTHOR_META_DB_PORT": "6442",
        "OTHOR_SALES_DW_PORT": "6443",
        "OTHOR_ERP_DB_PORT": "4307",
    }
    res_override = doc.check_ports(env=env, port_free=all_free)
    assert checked == [9000, 9026, 2026, 6442, 6443, 4307]
    assert len(res_override) == 1 and res_override[0].ok


def test_check_ports_taken_and_invalid() -> None:
    doc = _doctor()

    res = doc.check_ports(env={}, port_free=lambda p: p != 8000)
    assert any(
        not r.ok and "Port 8000 is taken" in r.message and "OTHOR_APP_PORT=" in r.message
        for r in res
    )

    bad = doc.check_ports(env={"OTHOR_APP_PORT": "notaport"}, port_free=lambda _p: True)
    assert any(not r.ok and "OTHOR_APP_PORT" in r.message for r in bad)


def test_is_port_free_uses_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = _doctor()

    class FakeSock:
        def __init__(self, should_fail: bool) -> None:
            self._should_fail = should_fail

        def __enter__(self) -> FakeSock:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def bind(self, _addr: tuple[str, int]) -> None:
            if self._should_fail:
                raise OSError("address in use")

    monkeypatch.setattr(doc.socket, "socket", lambda *_a, **_kw: FakeSock(False))
    assert doc._is_port_free(8000) is True

    monkeypatch.setattr(doc.socket, "socket", lambda *_a, **_kw: FakeSock(True))
    assert doc._is_port_free(8000) is False


def test_main_exit_codes_and_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = _doctor()

    monkeypatch.setattr(
        doc,
        "run_checks",
        lambda: [doc.CheckResult(True, "Docker 27.3 · daemon answering · Compose v2")],
    )
    assert doc.main() == 0
    out = capsys.readouterr().out
    assert "✓ Docker 27.3" in out

    monkeypatch.setattr(
        doc,
        "run_checks",
        lambda: [
            doc.CheckResult(True, "uv 0.5 · make 4.3"),
            doc.CheckResult(
                False, "Port 8000 is taken. Free it, or run: OTHOR_APP_PORT=8080 make demo"
            ),
        ],
    )
    assert doc.main() == 1
    out2 = capsys.readouterr().out
    assert "✗ Port 8000 is taken" in out2
    assert "1 problem found." in out2
