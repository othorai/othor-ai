# SPDX-License-Identifier: Apache-2.0
"""Tests for the local prerequisite checker."""

import subprocess

from scripts import doctor


def test_check_docker_success(monkeypatch, capsys):
    """Docker CLI and daemon should both pass when Docker responds."""
    monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/docker")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=args,
            returncode=0,
            stdout="Client:\n Version: 29.1.3\nServer:\n Version: 29.1.3\n",
            stderr="",
        )

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    assert doctor.check_docker() == (True, True)

    output = capsys.readouterr().out
    assert "✓ Docker CLI" in output
    assert "✓ Docker daemon" in output


def test_check_docker_missing_cli(monkeypatch, capsys):
    """A missing Docker CLI should fail without executing a subprocess."""
    monkeypatch.setattr(doctor.shutil, "which", lambda _: None)

    def unexpected_run(*args, **kwargs):
        raise AssertionError("Docker subprocess should not run")

    monkeypatch.setattr(doctor.subprocess, "run", unexpected_run)

    assert doctor.check_docker() == (False, False)

    output = capsys.readouterr().out
    assert "✗ Docker CLI" in output
    assert "✗ Docker daemon" in output
    assert "not checked" in output


def test_check_compose_v2_success(monkeypatch, capsys):
    """Docker Compose v2 should pass."""
    monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/docker")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=args,
            returncode=0,
            stdout="Docker Compose version v2.40.3\n",
            stderr="",
        )

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    assert doctor.check_compose() is True

    output = capsys.readouterr().out
    assert "✓ Docker Compose" in output
    assert "v2.40.3" in output


def test_check_compose_v1_rejected(monkeypatch, capsys):
    """Docker Compose v1 should fail the prerequisite check."""
    monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/docker")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=args,
            returncode=0,
            stdout="docker-compose version 1.29.2\n",
            stderr="",
        )

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    assert doctor.check_compose() is False

    output = capsys.readouterr().out
    assert "✗ Docker Compose" in output
    assert "Compose v2 not found" in output


def test_check_tools_success(monkeypatch, capsys):
    """Both required tools should pass when available."""
    monkeypatch.setattr(
        doctor.shutil,
        "which",
        lambda name: f"/usr/bin/{name}",
    )

    assert doctor.check_tools() == (True, True)

    output = capsys.readouterr().out
    assert "✓ uv" in output
    assert "✓ make" in output


def test_check_tools_missing_uv(monkeypatch, capsys):
    """A missing uv executable should fail its individual check."""
    monkeypatch.setattr(
        doctor.shutil,
        "which",
        lambda name: None if name == "uv" else "/usr/bin/make",
    )

    assert doctor.check_tools() == (False, True)

    output = capsys.readouterr().out
    assert "✗ uv" in output
    assert "✓ make" in output
    assert "docs.astral.sh/uv" in output


def test_check_platform_wsl2(monkeypatch, capsys):
    """WSL 2 should pass."""
    monkeypatch.setattr(doctor.platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        doctor.platform,
        "release",
        lambda: "6.6.114.1-microsoft-standard-WSL2",
    )
    monkeypatch.delenv("WSL_INTEROP", raising=False)

    assert doctor.check_platform() is True

    assert "✓ Windows / WSL" in capsys.readouterr().out


def test_check_platform_wsl1(monkeypatch, capsys):
    """WSL 1 should fail."""
    monkeypatch.setattr(doctor.platform, "system", lambda: "Linux")
    monkeypatch.setattr(doctor.platform, "release", lambda: "4.4.0-Microsoft")
    monkeypatch.setenv("WSL_INTEROP", "/run/WSL/123_interop")

    assert doctor.check_platform() is False

    output = capsys.readouterr().out
    assert "✗ Windows / WSL" in output
    assert "wsl --set-version" in output


def test_check_platform_native_linux(monkeypatch, capsys):
    """Native Linux should pass without requiring WSL."""
    monkeypatch.setattr(doctor.platform, "system", lambda: "Linux")
    monkeypatch.setattr(doctor.platform, "release", lambda: "6.8.0-generic")
    monkeypatch.delenv("WSL_INTEROP", raising=False)

    assert doctor.check_platform() is True

    assert "Linux host; WSL is not required" in capsys.readouterr().out


def test_check_ports_all_available(monkeypatch, capsys):
    """All six default ports should pass when binding succeeds."""

    class FakeSocket:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def bind(self, address):
            pass

    monkeypatch.setattr(doctor.socket, "socket", FakeSocket)

    assert doctor.check_ports() is True

    output = capsys.readouterr().out
    assert output.count("✓ Port") == 6


def test_check_ports_occupied(monkeypatch, capsys):
    """An occupied port should fail without stopping other port checks."""

    class FakeSocket:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def bind(self, address):
            if address[1] == 8000:
                raise OSError("Address already in use")

    monkeypatch.setattr(doctor.socket, "socket", FakeSocket)

    assert doctor.check_ports() is False

    output = capsys.readouterr().out
    assert "✗ Port OTHOR_APP_PORT" in output
    assert output.count("✓ Port") == 5


def test_check_ports_invalid_override(monkeypatch, capsys):
    """Invalid environment-variable port values should fail safely."""
    monkeypatch.setenv("OTHOR_APP_PORT", "not-a-port")

    class FakeSocket:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def bind(self, address):
            pass

    monkeypatch.setattr(doctor.socket, "socket", FakeSocket)

    assert doctor.check_ports() is False

    output = capsys.readouterr().out
    assert "✗ Port OTHOR_APP_PORT" in output
    assert "invalid port value" in output
    assert output.count("✓ Port") == 5


def test_main_success(monkeypatch, capsys):
    """Main should return zero when every check passes."""
    monkeypatch.setattr(doctor, "check_docker", lambda: (True, True))
    monkeypatch.setattr(doctor, "check_compose", lambda: True)
    monkeypatch.setattr(doctor, "check_tools", lambda: (True, True))
    monkeypatch.setattr(doctor, "check_platform", lambda: True)
    monkeypatch.setattr(doctor, "check_ports", lambda: True)

    assert doctor.main() == 0

    output = capsys.readouterr().out
    assert "Results: 7/7 checks passed." in output


def test_main_failure(monkeypatch, capsys):
    """Main should return nonzero when any check fails."""
    monkeypatch.setattr(doctor, "check_docker", lambda: (True, False))
    monkeypatch.setattr(doctor, "check_compose", lambda: True)
    monkeypatch.setattr(doctor, "check_tools", lambda: (True, True))
    monkeypatch.setattr(doctor, "check_platform", lambda: True)
    monkeypatch.setattr(doctor, "check_ports", lambda: True)

    assert doctor.main() == 1

    output = capsys.readouterr().out
    assert "Results: 6/7 checks passed." in output


def test_check_ports_valid_override(monkeypatch, capsys):
    bound_ports = []

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def bind(self, address):
            bound_ports.append(address[1])

    monkeypatch.setattr(doctor.socket, "socket", lambda *args: FakeSocket())
    monkeypatch.setenv("OTHOR_APP_PORT", "9000")

    assert doctor.check_ports() is True
    assert 9000 in bound_ports
    assert len(bound_ports) == 6
