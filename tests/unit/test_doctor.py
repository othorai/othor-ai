# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import subprocess
from pathlib import Path

from scripts import doctor


def completed(
    args: tuple[str, ...], stdout: str, returncode: int = 0
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args, returncode, stdout, "")


def test_docker_reports_a_daemon_that_does_not_answer(monkeypatch) -> None:
    def fake_run(args, **kwargs):
        if args == ("docker", "--version"):
            return completed(args, "Docker version 27.3.1, build abc")
        if args == ("docker", "version"):
            return completed(args, "Client: Docker Engine", 1)
        raise AssertionError(args)

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    results = doctor.check_docker()

    assert [result.passed for result in results] == [False]
    assert "daemon is not answering" in results[0].detail
    assert results[0].fix == "Start Docker Desktop, then run: docker version"


def test_docker_reports_compose_v2_after_a_healthy_daemon(monkeypatch) -> None:
    def fake_run(args, **kwargs):
        output = {
            ("docker", "--version"): "Docker version 27.3.1, build abc",
            ("docker", "version"): "Client:\n Server: Docker Engine",
            ("docker", "compose", "version"): "Docker Compose version v2.31.0",
        }[args]
        return completed(args, output)

    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    assert [result.detail for result in doctor.check_docker()] == [
        "Docker 27.3.1 · daemon answering",
        "Compose v2.31.0",
    ]


def test_wsl1_has_the_power_shell_conversion_command() -> None:
    results = doctor.check_windows(system="linux", release="4.19.128-microsoft", environ={})

    assert results[0].passed is False
    assert results[0].fix == "Convert it in PowerShell: wsl --set-version <distro> 2"


def test_ports_honour_overrides_and_report_the_taken_one(monkeypatch) -> None:
    bound: list[tuple[str, int]] = []

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def setsockopt(self, *args) -> None:
            return None

        def bind(self, address: tuple[str, int]) -> None:
            bound.append(address)
            if address[1] == 8080:
                raise OSError("in use")

    monkeypatch.setattr(doctor.socket, "socket", lambda *args: Socket())

    results = doctor.check_ports({"OTHOR_APP_PORT": "8080"})

    failed = next(result for result in results if not result.passed)
    assert failed.detail == "Port 8080 is taken (OTHOR_APP_PORT)."
    assert failed.fix == "Free it, or run: OTHOR_APP_PORT=8081 make demo"
    assert ("127.0.0.1", 8080) in bound
    assert ("127.0.0.1", 8026) in bound


def test_duplicate_port_override_is_refused_before_docker_can_bind() -> None:
    calls: list[int] = []

    results = doctor.check_ports(
        {"OTHOR_APP_PORT": "8026"}, probe=lambda port: calls.append(port) or True
    )

    assert any("both OTHOR_APP_PORT and OTHOR_MAILPIT_PORT" in result.detail for result in results)
    assert 8026 not in calls


def test_read_dotenv_handles_comments_export_and_quotes(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "# local ports\n export OTHOR_APP_PORT = '8080'\nOTHOR_SMTP_PORT=1027 # mail\n",
        encoding="utf-8",
    )

    assert doctor.read_dotenv(dotenv) == {
        "OTHOR_APP_PORT": "8080",
        "OTHOR_SMTP_PORT": "1027",
    }


def test_ports_use_dotenv_overrides_when_the_shell_does_not_set_them() -> None:
    checked: list[int] = []

    results = doctor.check_ports(
        {}, probe=lambda port: checked.append(port) or True, dotenv={"OTHOR_APP_PORT": "8080"}
    )

    assert all(result.passed for result in results)
    assert 8080 in checked
    assert 8000 not in checked


def test_shell_environment_wins_over_dotenv_port_override() -> None:
    checked: list[int] = []

    doctor.check_ports(
        {"OTHOR_APP_PORT": "9000"},
        probe=lambda port: checked.append(port) or True,
        dotenv={"OTHOR_APP_PORT": "8080"},
    )

    assert 9000 in checked
    assert 8080 not in checked


def test_invalid_dotenv_port_is_reported() -> None:
    results = doctor.check_ports({}, probe=lambda port: True, dotenv={"OTHOR_APP_PORT": "nope"})

    assert results[0].detail == "OTHOR_APP_PORT='nope' is not a valid TCP port."


def test_full_check_set_includes_tools_windows_and_ports() -> None:
    def fake_runner(args):
        output = {
            ("docker", "--version"): "Docker version 27.3.1",
            ("docker", "version"): "Client:\nServer: Docker Engine",
            ("docker", "compose", "version"): "Docker Compose version v2.31.0",
            ("uv", "--version"): "uv 0.5.1",
            ("make", "--version"): "GNU Make 4.3",
        }[tuple(args)]
        return completed(tuple(args), output)

    results = doctor.checks(
        runner=fake_runner,
        environ={},
        system="linux",
        release="6.6.0-microsoft-standard-WSL2",
        probe=lambda port: True,
    )

    assert all(result.passed for result in results)
    assert len(results) == 11
