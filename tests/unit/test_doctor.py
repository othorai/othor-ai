# SPDX-License-Identifier: Apache-2.0
"""`make doctor` (scripts/doctor.py): every check on fake docker, sockets, platform and env, so
none of it needs Docker or a free port on the machine running the tests."""

from __future__ import annotations

import importlib.util
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("doctor", ROOT / "scripts" / "doctor.py")
assert _spec and _spec.loader
doctor = importlib.util.module_from_spec(_spec)
sys.modules["doctor"] = doctor  # dataclasses looks the module up by name
_spec.loader.exec_module(doctor)


def fake_runner(table: dict[tuple[str, ...], tuple[int, str]]):
    def runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        code, out = table.get(tuple(cmd), (127, ""))
        return subprocess.CompletedProcess(cmd, code, out, "")

    return runner


HEALTHY = {
    ("docker", "version"): (0, "Client:\n Version: 27\n\nServer: Docker Desktop\n Version: 27"),
    ("docker", "compose", "version"): (0, "Docker Compose version v2.29.1"),
}


def everything(**over):
    kw = {
        "env": {},
        "runner": fake_runner(HEALTHY),
        "which": lambda name: f"/usr/bin/{name}",
        "in_use": lambda port: False,
        "platform": "darwin",
        "proc_version": lambda: "",
    }
    kw.update(over)
    return doctor.collect(**kw)


def failing(checks):
    return [c for c in checks if not c.ok]


def test_everything_fine_passes_and_says_so():
    checks = everything()
    assert not failing(checks)
    assert "All good" in doctor.render(checks)


def test_docker_client_without_server_fails():
    only_client = {**HEALTHY, ("docker", "version"): (1, "Client:\n Version: 27\n")}
    bad = failing(everything(runner=fake_runner(only_client)))
    assert [c.name for c in bad] == ["Docker is running (docker version shows a Server section)"]
    assert "WSL integration" in bad[0].fix


def test_docker_exit_zero_but_no_server_section_still_fails():
    odd = {**HEALTHY, ("docker", "version"): (0, "Client:\n Version: 27\n")}
    assert len(failing(everything(runner=fake_runner(odd)))) == 1


def test_missing_docker_skips_daemon_checks():
    bad = failing(everything(which=lambda n: None if n == "docker" else f"/bin/{n}"))
    assert [c.name for c in bad] == ["docker is installed"]


def test_old_compose_v1_fails():
    v1 = {**HEALTHY, ("docker", "compose", "version"): (125, "docker: 'compose' is not a command")}
    bad = failing(everything(runner=fake_runner(v1)))
    assert [c.name for c in bad] == ["Docker Compose v2 is available"]


@pytest.mark.parametrize("tool", ["make", "uv"])
def test_missing_make_or_uv_gives_the_install_command(tool):
    bad = failing(everything(which=lambda n: None if n == tool else f"/bin/{n}"))
    assert len(bad) == 1 and tool in bad[0].name and bad[0].fix


def test_port_in_use_is_named_with_its_override_variable():
    bad = failing(everything(in_use=lambda port: port == 5443))
    assert len(bad) == 1
    assert "5443" in bad[0].name
    assert "OTHOR_SALES_DW_PORT=<free port> make demo" in bad[0].fix


def test_port_override_variable_is_honoured():
    seen = []
    everything(env={"OTHOR_APP_PORT": "9000"}, in_use=lambda p: seen.append(p) or False)
    assert 9000 in seen and 8000 not in seen
    assert sorted(seen) == [1026, 3307, 5442, 5443, 8026, 9000]


def test_garbage_override_falls_back_to_default():
    assert doctor.host_port(8000, "OTHOR_APP_PORT", {"OTHOR_APP_PORT": "abc"}) == 8000
    assert doctor.host_port(8000, "OTHOR_APP_PORT", {"OTHOR_APP_PORT": " 9001 "}) == 9001


def test_native_windows_is_told_to_use_wsl2():
    bad = failing(everything(platform="win32"))
    assert len(bad) == 1 and "WSL 2" in bad[0].name


def test_wsl1_fails_and_wsl2_passes():
    wsl1 = failing(everything(platform="linux", proc_version=lambda: "Linux 4.4.0-19041-Microsoft"))
    assert [c.name for c in wsl1] == ["WSL is version 2"]
    assert "wsl --set-version" in wsl1[0].fix
    wsl2 = everything(platform="linux", proc_version=lambda: "Linux 5.15.0-microsoft-standard-WSL2")
    assert not failing(wsl2)


def test_plain_linux_has_no_wsl_line():
    names = [
        c.name for c in everything(platform="linux", proc_version=lambda: "Linux 6.8.0-generic")
    ]
    assert not any("WSL" in n for n in names)


def test_render_marks_each_line_and_counts_problems():
    out = doctor.render([doctor.Check("a", True), doctor.Check("b", False, "do x")])
    assert out.splitlines()[0] == "✓ a"
    assert "✗ b" in out and "fix: do x" in out
    assert "1 thing to fix" in out


class FakeSock:
    def __init__(self, busy: bool):
        self.busy, self.closed = busy, False

    def bind(self, addr):
        if self.busy:
            raise OSError("in use")

    def close(self):
        self.closed = True


def test_port_in_use_binds_like_docker_and_always_closes():
    busy, free = FakeSock(True), FakeSock(False)
    assert doctor.port_in_use(1, lambda: busy) is True
    assert doctor.port_in_use(1, lambda: free) is False
    assert busy.closed and free.closed


def test_real_socket_detects_a_held_port():
    holder = socket.socket()
    holder.bind(("0.0.0.0", 0))  # noqa: S104
    try:
        assert doctor.port_in_use(holder.getsockname()[1]) is True
    finally:
        holder.close()


def test_run_turns_a_missing_binary_into_a_failed_result():
    assert doctor.run(["definitely-not-a-real-binary-xyz"]).returncode == 127
