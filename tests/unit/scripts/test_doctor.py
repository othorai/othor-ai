# SPDX-License-Identifier: Apache-2.0
"""scripts/doctor.py: every check runs without Docker, with subprocess and sockets mocked."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType
from typing import ClassVar

import pytest

_PATH = Path(__file__).resolve().parents[3] / "scripts" / "doctor.py"
_spec = importlib.util.spec_from_file_location("doctor", _PATH)
assert _spec and _spec.loader
doctor: ModuleType = importlib.util.module_from_spec(_spec)
import sys  # noqa: E402

sys.modules["doctor"] = doctor
_spec.loader.exec_module(doctor)

SERVER = "Client:\n Version: 27.3.1\nServer: Docker Desktop\n Engine:\n  Version: 27.3.1\n"


def cp(code: int, out: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, "")


def which_all(name: str) -> str:
    return f"/usr/bin/{name}"


def test_docker_ok() -> None:
    def runner(cmd):  # type: ignore[no-untyped-def]
        return (
            cp(0, SERVER)
            if cmd == ["docker", "version"]
            else cp(0, "Docker Compose version v2.29.7")
        )

    r = doctor.check_docker(runner, which_all)
    assert r.ok and "27.3.1" in r.message and "2.29.7" in r.message


def test_docker_missing() -> None:
    r = doctor.check_docker(lambda c: cp(0), lambda n: None)
    assert not r.ok and "not installed" in r.message and r.fix


def test_docker_daemon_down_has_client_only() -> None:
    r = doctor.check_docker(lambda c: cp(1, "Client:\n Version: 27.3.1\n"), which_all)
    assert not r.ok and "daemon" in r.message and any("WSL integration" in f for f in r.fix)


def test_docker_timeout_counts_as_not_answering() -> None:
    def runner(cmd):  # type: ignore[no-untyped-def]
        raise subprocess.TimeoutExpired(cmd, 15)

    assert not doctor.check_docker(runner, which_all).ok


def test_compose_v1_rejected() -> None:
    def runner(cmd):  # type: ignore[no-untyped-def]
        return (
            cp(0, SERVER)
            if cmd == ["docker", "version"]
            else cp(0, "Docker Compose version v1.29.2")
        )

    r = doctor.check_docker(runner, which_all)
    assert not r.ok and "Compose v2" in r.message


@pytest.mark.parametrize(
    ("have", "missing"),
    [({"uv", "make"}, []), ({"uv"}, ["make"]), ({"make"}, ["uv"]), (set(), ["uv", "make"])],
)
def test_tools(have: set[str], missing: list[str]) -> None:
    r = doctor.check_tools(lambda c: cp(0, "x 1.2.3"), lambda n: "/bin/x" if n in have else None)
    assert r.ok == (not missing)
    for m in missing:
        assert m in r.message


def test_wsl1_fails_with_fix() -> None:
    r = doctor.check_wsl("Linux", "4.4.0-19041-Microsoft", {})
    assert r and not r.ok and "WSL 1" in r.message and r.fix == ["wsl --set-version <distro> 2"]


def test_custom_kernel_is_unknown_not_wsl1() -> None:
    r = doctor.check_wsl("Linux", "6.6.36.3-custom-kernel", {"WSL_DISTRO_NAME": "Ubuntu"})
    assert r and r.ok and r.unknown and "could not be confirmed" in r.message
    assert any("wsl -l -v" in f for f in r.fix)


def test_unknown_wsl_is_marked_with_question_mark_and_does_not_fail() -> None:
    r = doctor.check_wsl("Linux", "5.15.0-custom", {"WSL_DISTRO_NAME": "Debian"})
    assert r
    out = doctor.render([r])
    assert out.startswith("? Running in WSL") and out.endswith("All checks passed. Run: make demo")


def test_wsl2_passes() -> None:
    r = doctor.check_wsl("Linux", "5.15.167.4-microsoft-standard-WSL2", {})
    assert r and r.ok


def test_plain_linux_and_mac_skip_wsl() -> None:
    assert doctor.check_wsl("Linux", "6.8.0-generic", {}) is None
    assert doctor.check_wsl("Darwin", "23.1.0", {}) is None


def test_native_windows_fails() -> None:
    r = doctor.check_wsl("Windows", "10", {})
    assert r and not r.ok and "WSL 2" in r.message


def test_ports_defaults_and_conflict() -> None:
    res = doctor.check_ports({}, lambda p: p == 8000)
    assert len(res) == 6
    bad = [r for r in res if not r.ok]
    assert len(bad) == 1
    assert "Port 8000" in bad[0].message and bad[0].fix == ["OTHOR_APP_PORT=8080 make demo"]


def test_ports_honour_overrides() -> None:
    seen: list[int] = []

    def in_use(p: int) -> bool:
        seen.append(p)
        return False

    doctor.check_ports({"OTHOR_APP_PORT": "9000", "OTHOR_ERP_DB_PORT": "3400"}, in_use)
    assert 9000 in seen and 3400 in seen and 8000 not in seen and 3307 not in seen
    assert {8026, 1026, 5442, 5443} <= set(seen)


def test_bad_port_value() -> None:
    res = doctor.check_ports({"OTHOR_APP_PORT": "abc"}, lambda p: False)
    assert not res[0].ok and "OTHOR_APP_PORT" in res[0].message


def test_render_and_exit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    good = doctor.Result(True, "fine")
    bad = doctor.Result(False, "broken", ["do this"])
    out = doctor.render([good, bad, bad])
    assert "✓ fine" in out and "✗ broken" in out and "    do this" in out
    assert out.endswith("2 problems found.")
    assert doctor.render([good]).startswith("✓ fine")
    monkeypatch.setattr(doctor, "collect", lambda: [good])
    assert doctor.main() == 0
    monkeypatch.setattr(doctor, "collect", lambda: [good, bad])
    assert doctor.main() == 1


@pytest.mark.parametrize("value", ["0", "70000", "-5", "80.5", " "])
def test_out_of_range_or_junk_port_values_fail(value: str) -> None:
    res = doctor.check_ports({"OTHOR_SMTP_PORT": value}, lambda p: False)
    bad = [r for r in res if not r.ok]
    assert (
        len(bad) == 1
        and "OTHOR_SMTP_PORT" in bad[0].message
        and bad[0].fix == ["unset OTHOR_SMTP_PORT"]
    )


def test_docker_binary_vanishes_between_calls() -> None:
    def runner(cmd):  # type: ignore[no-untyped-def]
        if cmd == ["docker", "version"]:
            return cp(0, SERVER)
        raise FileNotFoundError("docker")

    r = doctor.check_docker(runner, which_all)
    assert not r.ok and "Compose v2" in r.message


def test_docker_server_section_required_even_on_exit_zero() -> None:
    r = doctor.check_docker(lambda c: cp(0, "Client:\n Version: 27.3.1\n"), which_all)
    assert not r.ok and "daemon" in r.message


def test_compose_v5_style_version_accepted() -> None:
    def runner(cmd):  # type: ignore[no-untyped-def]
        return (
            cp(0, SERVER)
            if cmd == ["docker", "version"]
            else cp(0, "Docker Compose version 2.40.3")
        )

    assert doctor.check_docker(runner, which_all).ok


def test_compose_v5_real_output_accepted() -> None:
    """Real GitHub runner output: Docker Compose version v5.1.3 (found by CI run 46247685722)."""

    def runner(cmd):  # type: ignore[no-untyped-def]
        return (
            cp(0, SERVER)
            if cmd == ["docker", "version"]
            else cp(0, "Docker Compose version v5.1.3")
        )

    assert doctor.check_docker(runner, which_all).ok


def test_collect_orders_checks_and_skips_wsl_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    ok = doctor.Result(True, "x")
    monkeypatch.setattr(doctor, "check_docker", lambda: ok)
    monkeypatch.setattr(doctor, "check_tools", lambda: ok)
    monkeypatch.setattr(doctor, "check_wsl", lambda: None)
    monkeypatch.setattr(doctor, "check_ports", lambda: [ok] * 6)
    assert len(doctor.collect()) == 8
    monkeypatch.setattr(doctor, "check_wsl", lambda: ok)
    assert len(doctor.collect()) == 9


def test_script_runs_as_a_program_and_exits_nonzero_on_a_failed_check(tmp_path: Path) -> None:
    """End to end in a child process: PATH has no docker, so the first check must fail."""
    import os

    env = {**os.environ, "PATH": str(tmp_path)}
    proc = subprocess.run(
        [sys.executable, str(_PATH)], capture_output=True, text=True, env=env, check=False
    )
    assert proc.returncode == 1
    assert "✗ Docker is not installed." in proc.stdout
    assert "problem" in proc.stdout.splitlines()[-1]


def test_tools_report_versions() -> None:
    def runner(cmd):  # type: ignore[no-untyped-def]
        return cp(
            0, "uv 0.5.4 (abc 2024-11-20)" if cmd[0] == "uv" else "GNU Make 4.3\nBuilt for x86"
        )

    r = doctor.check_tools(runner, which_all)
    assert r.ok and r.message == "uv 0.5.4 · make 4.3"


def test_tools_version_probe_failure_still_passes() -> None:
    def runner(cmd):  # type: ignore[no-untyped-def]
        raise OSError("boom")

    r = doctor.check_tools(runner, which_all)
    assert r.ok and r.message == "uv · make"


def _fake_docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    """A real `docker` executable first on PATH, so the real subprocess code path runs."""
    import os
    import stat

    exe = tmp_path / "docker"
    exe.write_text("#!/bin/sh\n" + script)
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")


_OK_VERSION = (
    "Client:\\n Version: 27.3.1\\n\\nServer: Docker Desktop 4.34\\n Engine:\\n  Version: 27.3.1\\n"
)


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shell-script fake docker")
def test_real_subprocess_path_daemon_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_docker(
        tmp_path,
        monkeypatch,
        f'if [ "$1" = version ]; then printf "{_OK_VERSION}"; exit 0; fi\n'
        'if [ "$1" = compose ]; then echo "Docker Compose version v2.29.7"; exit 0; fi\n',
    )
    r = doctor.check_docker()
    assert r.ok and "27.3.1" in r.message and "2.29.7" in r.message


@pytest.mark.skipif(sys.platform == "win32", reason="uses a shell-script fake docker")
def test_real_subprocess_path_daemon_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_docker(
        tmp_path,
        monkeypatch,
        'if [ "$1" = version ]; then printf "Client:\\n Version: 27.3.1\\n"; '
        'echo "Cannot connect to the Docker daemon" >&2; exit 1; fi\n',
    )
    r = doctor.check_docker()
    assert not r.ok and "daemon" in r.message


class FakeSocket:
    """A socket whose bind() fails for chosen (family, port) pairs; nothing touches the network."""

    busy: ClassVar[dict[tuple[int, int], int]] = {}  # (family, port) -> errno
    binds: ClassVar[list[tuple[int, str, int]]] = []

    def __init__(self, family: int = 0, *a: object, **k: object) -> None:
        self.family = family

    def __enter__(self) -> FakeSocket:
        return self

    def __exit__(self, *a: object) -> None:
        return None

    def setsockopt(self, *a: object) -> None:
        return None

    def bind(self, addr: tuple[str, int]) -> None:
        host, port = addr
        FakeSocket.binds.append((self.family, host, port))
        code = FakeSocket.busy.get((self.family, port))
        if code is not None:
            raise OSError(code, "mock")


@pytest.fixture
def fake_sockets(monkeypatch: pytest.MonkeyPatch) -> type[FakeSocket]:
    FakeSocket.busy = {}
    FakeSocket.binds = []
    monkeypatch.setattr(doctor.socket, "socket", FakeSocket)
    return FakeSocket


def test_port_free_binds_all_interfaces_like_docker(fake_sockets: type[FakeSocket]) -> None:
    import socket

    assert not doctor.port_in_use(8000)
    assert (socket.AF_INET, "0.0.0.0", 8000) in fake_sockets.binds  # noqa: S104
    assert (socket.AF_INET6, "::", 8000) in fake_sockets.binds


def test_port_taken_on_ipv4(fake_sockets: type[FakeSocket]) -> None:
    import errno
    import socket

    fake_sockets.busy[(socket.AF_INET, 8000)] = errno.EADDRINUSE
    assert doctor.port_in_use(8000)


def test_port_taken_on_ipv6_only(fake_sockets: type[FakeSocket]) -> None:
    import errno
    import socket

    fake_sockets.busy[(socket.AF_INET6, 8000)] = errno.EADDRINUSE
    assert doctor.port_in_use(8000)


def test_permission_denied_counts_as_taken(fake_sockets: type[FakeSocket]) -> None:
    import errno
    import socket

    fake_sockets.busy[(socket.AF_INET, 80)] = errno.EACCES
    assert doctor.port_in_use(80)


def test_ipv6_unsupported_is_not_an_error(fake_sockets: type[FakeSocket]) -> None:
    import errno
    import socket

    fake_sockets.busy[(socket.AF_INET6, 8000)] = errno.EAFNOSUPPORT
    assert not doctor.port_in_use(8000)


def test_other_ipv4_bind_failure_counts_as_taken(fake_sockets: type[FakeSocket]) -> None:
    import errno
    import socket

    fake_sockets.busy[(socket.AF_INET, 8000)] = errno.EADDRNOTAVAIL
    assert doctor.port_in_use(8000)
