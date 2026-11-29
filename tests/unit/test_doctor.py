# SPDX-License-Identifier: Apache-2.0
<<<<<<< HEAD
"""Tests for scripts/doctor.py.

All subprocess calls and socket connections are mocked, so these tests run
without Docker, uv or any network service (compatible with ``make test-fast``).
"""
=======
"""`make doctor` (scripts/doctor.py): the preflight a first-time self-hoster runs before
`make demo`. No Docker needed: every subprocess call and socket is faked."""
>>>>>>> upstream/main

from __future__ import annotations

import importlib.util
<<<<<<< HEAD
import sys
from pathlib import Path
from typing import ClassVar
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Import the module under test from the scripts/ directory
# ---------------------------------------------------------------------------

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_doctor():  # type: ignore[return]
    spec = importlib.util.spec_from_file_location("doctor", _SCRIPTS_DIR / "doctor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["doctor"] = mod  # required so @dataclass can resolve cls.__module__
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


doctor = _load_doctor()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_run(responses: dict[tuple[str, ...], tuple[int, str, str]]):
    """Return a fake ``_run`` that maps cmd-tuples to (rc, stdout, stderr)."""

    def fake_run(cmd: list[str], *, timeout: int = 10) -> tuple[int, str, str]:
        key = tuple(cmd)
        if key in responses:
            return responses[key]
        # default: command not found
        return 1, "", f"{cmd[0]}: command not found"

    return fake_run


# ---------------------------------------------------------------------------
# check_docker
# ---------------------------------------------------------------------------


class TestCheckDocker:
    _DOCKER_VERSION_OK: ClassVar[dict[tuple[str, ...], tuple[int, str, str]]] = {
        ("docker", "--version"): (0, "Docker version 27.3.1, build deadbeef\n", ""),
        ("docker", "version", "--format", "{{.Server.Version}}"): (0, "27.3.1\n", ""),
        ("docker", "compose", "version", "--short"): (0, "2.29.7\n", ""),
    }

    def test_all_ok(self) -> None:
        with patch.object(doctor, "_run", side_effect=_make_run(self._DOCKER_VERSION_OK)):
            c = doctor.check_docker()
        assert c.ok
        assert "27.3.1" in c.message
        assert "Compose v2" in c.message

    def test_docker_not_installed(self) -> None:
        with patch.object(doctor, "_run", return_value=(1, "", "docker: command not found")):
            c = doctor.check_docker()
        assert not c.ok
        assert "not found" in c.message.lower()
        assert c.fix

    def test_daemon_not_running(self) -> None:
        responses = {
            ("docker", "--version"): (0, "Docker version 27.3.1\n", ""),
            ("docker", "version", "--format", "{{.Server.Version}}"): (1, "", "Cannot connect"),
        }
        with patch.object(doctor, "_run", side_effect=_make_run(responses)):
            c = doctor.check_docker()
        assert not c.ok
        assert "daemon" in c.message.lower()
        assert c.fix

    def test_compose_v2_missing(self) -> None:
        responses = {
            ("docker", "--version"): (0, "Docker version 27.3.1\n", ""),
            ("docker", "version", "--format", "{{.Server.Version}}"): (0, "27.3.1\n", ""),
            ("docker", "compose", "version", "--short"): (1, "", "unknown command"),
        }
        with patch.object(doctor, "_run", side_effect=_make_run(responses)):
            c = doctor.check_docker()
        assert not c.ok
        assert "Compose v2 not found" in c.message
        assert c.fix


# ---------------------------------------------------------------------------
# check_uv
# ---------------------------------------------------------------------------


class TestCheckUv:
    def test_ok(self) -> None:
        with patch.object(doctor, "_run", return_value=(0, "uv 0.5.3\n", "")):
            c = doctor.check_uv()
        assert c.ok
        assert "0.5.3" in c.message

    def test_not_found(self) -> None:
        with patch.object(doctor, "_run", return_value=(1, "", "uv: command not found")):
            c = doctor.check_uv()
        assert not c.ok
        assert c.fix
        assert "astral.sh" in c.fix


# ---------------------------------------------------------------------------
# check_make
# ---------------------------------------------------------------------------


class TestCheckMake:
    def test_ok(self) -> None:
        with patch.object(doctor, "_run", return_value=(0, "GNU Make 4.3\nBuilt for x86_64\n", "")):
            c = doctor.check_make()
        assert c.ok
        assert "4.3" in c.message

    def test_not_found(self) -> None:
        with patch.object(doctor, "_run", return_value=(1, "", "make: command not found")):
            c = doctor.check_make()
        assert not c.ok
        assert c.fix


# ---------------------------------------------------------------------------
# check_wsl
# ---------------------------------------------------------------------------


class TestCheckWsl:
    def test_not_wsl_no_proc_version(self) -> None:
        with patch("builtins.open", side_effect=OSError("no such file")):
            c = doctor.check_wsl()
        assert c.ok
        assert "skipped" in c.message.lower()

    def test_native_linux(self) -> None:
        m = MagicMock()
        m.read.return_value = "linux version 5.15.0 (gcc)"
        with patch("builtins.open", return_value=m):
            c = doctor.check_wsl()
        assert c.ok
        assert "skipped" in c.message.lower()

    def test_wsl2_in_proc_version(self) -> None:
        m = MagicMock()
        m.read.return_value = "linux version 5.15.153.1-microsoft-standard-wsl2"
        with patch("builtins.open", return_value=m):
            c = doctor.check_wsl()
        assert c.ok
        assert "WSL 2" in c.message

    def test_wsl2_via_run_wsl_dir(self) -> None:
        m = MagicMock()
        m.read.return_value = "linux version 5.10.102.1-microsoft-standard"  # no "wsl2"
        with (
            patch("builtins.open", return_value=m),
            patch("os.path.exists", return_value=True),
        ):
            c = doctor.check_wsl()
        assert c.ok
        assert "WSL 2" in c.message

    def test_wsl1_detected(self) -> None:
        m = MagicMock()
        m.read.return_value = "linux version 4.4.0-19041-microsoft"  # no wsl2, no /run/WSL
        with (
            patch("builtins.open", return_value=m),
            patch("os.path.exists", return_value=False),
            patch.dict("os.environ", {"WSL_DISTRO_NAME": "Ubuntu"}),
        ):
            c = doctor.check_wsl()
        assert not c.ok
        assert "WSL 1" in c.message
        assert "Ubuntu" in c.fix
        assert "wsl --set-version" in c.fix


# ---------------------------------------------------------------------------
# check_ports
# ---------------------------------------------------------------------------


class TestCheckPorts:
    def test_all_free(self) -> None:
        with patch.object(doctor, "_port_in_use", return_value=False):
            checks = doctor.check_ports()
        assert all(c.ok for c in checks)
        assert len(checks) == 6  # six ports defined

    def test_one_taken(self) -> None:
        # Only the first call (port 8000) is "taken"
        side_effects = [True] + [False] * 5
        with patch.object(doctor, "_port_in_use", side_effect=side_effects):
            checks = doctor.check_ports()
        taken = [c for c in checks if not c.ok]
        assert len(taken) == 1
        assert "8000" in taken[0].message
        assert "OTHOR_APP_PORT" in taken[0].fix

    def test_env_override_respected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OTHOR_APP_PORT", "8080")
        captured_ports: list[int] = []

        def fake_in_use(port: int) -> bool:
            captured_ports.append(port)
            return False

        with patch.object(doctor, "_port_in_use", side_effect=fake_in_use):
            doctor.check_ports()

        assert 8080 in captured_ports
        assert 8000 not in captured_ports

    def test_bad_env_override_falls_back_to_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OTHOR_APP_PORT", "not-a-number")
        captured_ports: list[int] = []

        def fake_in_use(port: int) -> bool:
            captured_ports.append(port)
            return False

        with patch.object(doctor, "_port_in_use", side_effect=fake_in_use):
            doctor.check_ports()

        assert 8000 in captured_ports


# ---------------------------------------------------------------------------
# run_checks integration
# ---------------------------------------------------------------------------


class TestRunChecks:
    def test_all_pass(self) -> None:
        _DOCKER_OK = {
            ("docker", "--version"): (0, "Docker version 27.3.1\n", ""),
            ("docker", "version", "--format", "{{.Server.Version}}"): (0, "27.3.1\n", ""),
            ("docker", "compose", "version", "--short"): (0, "2.29.7\n", ""),
        }
        _UV_MAKE_OK = {
            ("uv", "--version"): (0, "uv 0.5.3\n", ""),
            ("make", "--version"): (0, "GNU Make 4.3\n", ""),
        }

        def fake_run(cmd: list[str], *, timeout: int = 10) -> tuple[int, str, str]:
            key = tuple(cmd)
            combined = {**_DOCKER_OK, **_UV_MAKE_OK}
            return combined.get(key, (1, "", "not found"))

        with (
            patch.object(doctor, "_run", side_effect=fake_run),
            patch.object(doctor, "_port_in_use", return_value=False),
            patch("builtins.open", side_effect=OSError),
        ):
            report = doctor.run_checks()

        assert report.all_ok
        assert not report.failed

    def test_some_fail(self) -> None:
        with (
            patch.object(doctor, "_run", return_value=(1, "", "not found")),
            patch.object(doctor, "_port_in_use", return_value=True),
            patch("builtins.open", side_effect=OSError),
        ):
            report = doctor.run_checks()

        assert not report.all_ok
        assert len(report.failed) >= 3  # docker, uv, make at minimum


# ---------------------------------------------------------------------------
# main() exit codes and --json flag
# ---------------------------------------------------------------------------


class TestMain:
    def test_exit_0_when_all_ok(self, capsys: pytest.CaptureFixture[str]) -> None:
        with patch.object(doctor, "run_checks") as mock_rc:
            mock_rc.return_value = doctor.Report(
                checks=[doctor.Check(ok=True, message="\u2713 all good")]
            )
            code = doctor.main([])
        assert code == 0
        out = capsys.readouterr().out
        assert "All checks passed" in out

    def test_exit_1_when_failures(self, capsys: pytest.CaptureFixture[str]) -> None:
        with patch.object(doctor, "run_checks") as mock_rc:
            mock_rc.return_value = doctor.Report(
                checks=[
                    doctor.Check(ok=False, message="\u2717 broken", fix="fix it"),
                ]
            )
            code = doctor.main([])
        assert code == 1
        out = capsys.readouterr().out
        assert "1 problem found" in out

    def test_json_flag(self, capsys: pytest.CaptureFixture[str]) -> None:
        import json as json_mod

        with patch.object(doctor, "run_checks") as mock_rc:
            mock_rc.return_value = doctor.Report(
                checks=[doctor.Check(ok=True, message="\u2713 Docker 27")]
            )
            code = doctor.main(["--json"])
        assert code == 0
        payload = json_mod.loads(capsys.readouterr().out)
        assert isinstance(payload, list)
        assert payload[0]["ok"] is True


# ---------------------------------------------------------------------------
# _run() robustness — timeout and OSError
# ---------------------------------------------------------------------------


class TestRunHelper:
    def test_timeout_returns_nonzero(self) -> None:
        import subprocess

        with patch(
            "subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["docker"], timeout=10)
        ):
            rc, _out, err = doctor._run(["docker", "--version"])
        assert rc == 1
        assert "timed out" in err

    def test_oserror_returns_nonzero(self) -> None:
        with patch("subprocess.run", side_effect=OSError("permission denied")):
            rc, _out, err = doctor._run(["docker", "--version"])
        assert rc == 1
        assert "permission denied" in err


# ---------------------------------------------------------------------------
# _first_word() edge cases
# ---------------------------------------------------------------------------


class TestFirstWord:
    def test_empty_string(self) -> None:
        assert doctor._first_word("") == ""

    def test_whitespace_only(self) -> None:
        assert doctor._first_word("   ") == ""

    def test_single_word(self) -> None:
        assert doctor._first_word("hello") == "hello"

    def test_multiple_words(self) -> None:
        assert doctor._first_word("4.3 extra stuff") == "4.3"


# ---------------------------------------------------------------------------
# check_make() — make exists but prints no "GNU Make" line
# ---------------------------------------------------------------------------


class TestCheckMakeEdge:
    def test_make_exists_but_unrecognised_output(self) -> None:
        # Some systems ship a non-GNU make that prints something else
        with patch.object(doctor, "_run", return_value=(0, "make version 1.0\n", "")):
            c = doctor.check_make()
        # Should still pass (make is there), just version is blank
        assert c.ok
        assert "make" in c.message


# ---------------------------------------------------------------------------
# _print_report() — fix line format
# ---------------------------------------------------------------------------


class TestPrintReport:
    def test_fix_line_printed_with_arrow(self, capsys: pytest.CaptureFixture[str]) -> None:
        report = doctor.Report(
            checks=[
                doctor.Check(
                    ok=False,
                    message="\u2717 Port 8000 is taken.",
                    fix="OTHOR_APP_PORT=8080 make demo",
                ),
            ]
        )
        doctor._print_report(report)
        out = capsys.readouterr().out
        assert "→ OTHOR_APP_PORT=8080 make demo" in out

    def test_ok_check_no_fix_line(self, capsys: pytest.CaptureFixture[str]) -> None:
        report = doctor.Report(checks=[doctor.Check(ok=True, message="\u2713 Docker 27")])
        doctor._print_report(report)
        out = capsys.readouterr().out
        assert "→" not in out
        assert "All checks passed" in out


# ---------------------------------------------------------------------------
# main() — plural vs singular "problem(s)"
# ---------------------------------------------------------------------------


class TestMainPlural:
    def test_singular_problem(self, capsys: pytest.CaptureFixture[str]) -> None:
        with patch.object(doctor, "run_checks") as mock_rc:
            mock_rc.return_value = doctor.Report(
                checks=[doctor.Check(ok=False, message="\u2717 one thing broken", fix="fix it")]
            )
            doctor.main([])
        out = capsys.readouterr().out
        assert "1 problem found" in out
        assert "problems" not in out  # strictly singular

    def test_plural_problems(self, capsys: pytest.CaptureFixture[str]) -> None:
        with patch.object(doctor, "run_checks") as mock_rc:
            mock_rc.return_value = doctor.Report(
                checks=[
                    doctor.Check(ok=False, message="\u2717 broken 1", fix="fix 1"),
                    doctor.Check(ok=False, message="\u2717 broken 2", fix="fix 2"),
                ]
            )
            doctor.main([])
        out = capsys.readouterr().out
        assert "2 problems found" in out
=======
import io
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]

DOCKER_VERSION = """Client:
 Version:           27.3.1
 API version:       1.47

Server: Docker Desktop 4.36.0
 Engine:
  Version:          27.3.1
"""
DOCKER_NO_DAEMON = """Client:
 Version:           27.3.1
 API version:       1.47
"""
TOOLS = {"docker": "/usr/bin/docker", "uv": "/usr/bin/uv", "make": "/usr/bin/make"}
VERSIONS = {
    ("docker", "version"): (0, DOCKER_VERSION),
    ("docker", "compose", "version", "--short"): (0, "2.29.7\n"),
    ("uv", "--version"): (0, "uv 0.5.4 (Homebrew 2024-11-20)\n"),
    ("make", "--version"): (0, "GNU Make 4.3\n"),
}


def _doctor() -> ModuleType:
    spec = importlib.util.spec_from_file_location("doctor", ROOT / "scripts" / "doctor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["doctor"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def doctor(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """A machine where everything passes: tools installed, daemon up, macOS, ports free."""
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.delenv("WSL_INTEROP", raising=False)
    monkeypatch.setattr(mod, "OS", "darwin")
    monkeypatch.setattr(mod, "wsl_kind", lambda: "")
    monkeypatch.setattr(mod.shutil, "which", TOOLS.get)
    fake_run(monkeypatch, mod, VERSIONS)
    monkeypatch.setattr(mod, "port_free", lambda port: True)
    return mod


def fake_run(
    monkeypatch: pytest.MonkeyPatch,
    mod: ModuleType,
    answers: dict[tuple[str, ...], tuple[int, str]],
) -> None:
    def run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str] | None:
        if tuple(cmd) not in answers:
            return None
        code, out = answers[tuple(cmd)]
        return subprocess.CompletedProcess(list(cmd), code, out, "")

    monkeypatch.setattr(mod, "run", run)


def lines(mod: ModuleType) -> list[str]:
    return str(mod.report(mod.checks())).splitlines()


def test_everything_passes(doctor: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    assert doctor.main() == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "✓ Docker 27.3 · daemon answering"
    assert "✓ Compose v2 plugin 2.29 (`docker compose`)" in out
    assert "✓ uv 0.5" in out and "✓ make 4.3" in out
    assert "✓ Port 8000 free for the app" in out
    assert sum(line.startswith("✓ Port") for line in out) == 6
    assert out[-1] == "All good. Run make demo."
    assert not any("make down" in line for line in out)
    assert not any(line.startswith("✗") for line in out)


def test_daemon_not_answering(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_run(monkeypatch, doctor, {**VERSIONS, ("docker", "version"): (1, DOCKER_NO_DAEMON)})
    out = lines(doctor)
    assert out[0] == "✗ Docker is installed but its daemon isn't answering."
    assert out[1].startswith("    Start Docker Desktop")
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


def test_docker_missing_is_one_problem_with_an_install_link(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor.shutil, "which", {"uv": "/u", "make": "/m"}.get)
    out = lines(doctor)
    assert out[:2] == [
        "✗ Docker isn't installed.",
        "    Install Docker: https://docs.docker.com/get-docker/",
    ]
    assert not any("Compose" in line for line in out)  # no second ✗ for the same cause
    assert out[-1] == "1 problem found."


def test_compose_v1_only(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    answers = {**VERSIONS, ("docker", "compose", "version", "--short"): (1, "")}
    fake_run(monkeypatch, doctor, answers)
    out = lines(doctor)
    assert "✗ Docker Compose v2 (`docker compose`) isn't available." in out


@pytest.mark.parametrize(
    ("missing", "fix"),
    [("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"), ("make", "xcode-select --install")],
)
def test_missing_tool_says_how_to_install(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, missing: str, fix: str
) -> None:
    monkeypatch.setattr(
        doctor.shutil, "which", {k: v for k, v in TOOLS.items() if k != missing}.get
    )
    out = lines(doctor)
    i = out.index(f"✗ {missing} isn't installed.")
    assert out[i + 1] == f"    {fix}"


def test_make_on_linux_uses_apt(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor, "OS", "linux")
    monkeypatch.setattr(doctor.shutil, "which", {"docker": "/d", "uv": "/u"}.get)
    assert "    sudo apt install make" in lines(doctor)


def test_wsl1_is_caught_with_the_readme_fix(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor, "wsl_kind", lambda: "wsl1")
    out = lines(doctor)
    assert out[:2] == [
        "✗ Running in WSL 1. Convert it in PowerShell:",
        "    wsl --set-version <distro> 2",
    ]


def test_wsl2_passes_and_daemon_fix_names_wsl_integration(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor, "wsl_kind", lambda: "wsl2")
    fake_run(monkeypatch, doctor, {**VERSIONS, ("docker", "version"): (1, DOCKER_NO_DAEMON)})
    out = lines(doctor)
    assert out[0] == "✓ WSL 2"
    assert "    (Settings › Resources › WSL integration)." in out


def test_powershell_is_sent_to_wsl(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor, "wsl_kind", lambda: "windows")
    assert lines(doctor)[1] == "    Open a WSL 2 terminal and run make doctor there."


@pytest.mark.parametrize(
    ("release", "interop", "kind"),
    [
        ("5.15.153.1-microsoft-standard-WSL2", "", "wsl2"),
        ("4.4.0-19041-Microsoft", "", "wsl1"),
        ("5.10.16.3-microsoft-standard", "/run/WSL/1_interop", "wsl2"),
        ("6.8.0-45-generic", "", ""),
        ("24.1.0", "", ""),
    ],
)
def test_wsl_kind_from_the_kernel(
    monkeypatch: pytest.MonkeyPatch, release: str, interop: str, kind: str
) -> None:
    mod = _doctor()
    monkeypatch.setattr(mod, "OS", "linux")
    monkeypatch.setattr(mod.platform, "uname", lambda: type("U", (), {"release": release})())
    if interop:
        monkeypatch.setenv("WSL_INTEROP", interop)
    else:
        monkeypatch.delenv("WSL_INTEROP", raising=False)
    assert mod.wsl_kind() == kind


def test_taken_port_suggests_a_free_override(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = {8000, 8080}
    monkeypatch.setattr(doctor, "port_free", lambda port: port not in taken)
    out = lines(doctor)
    i = out.index("✗ Port 8000 is taken. Free it, or run:")
    assert out[i + 1] == "    OTHOR_APP_PORT=8081 make demo"
    assert out[-2] == "If Othor AI is already running, `make down` stops it and frees its ports."
    assert out[-1] == "1 problem found."


def test_overrides_are_honoured(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", "9000")
    monkeypatch.setenv("OTHOR_ERP_DB_PORT", "3310")
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    out = lines(doctor)
    assert checked == [9000, 8026, 1026, 5442, 5443, 3310]
    assert "✓ Port 9000 (OTHOR_APP_PORT) free for the app" in out


@pytest.mark.parametrize(
    ("value", "problem"), [("abc", "isn't a port number"), ("8026", "is set twice")]
)
def test_bad_overrides(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str, problem: str
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", value)
    out = "\n".join(lines(doctor))
    assert problem in out
    assert doctor.main() == 1


class _Socket:
    def __init__(self, refuse: bool, bound: list[tuple[str, int]], opts: list[int]) -> None:
        self.refuse, self.bound, self.opts = refuse, bound, opts

    def setsockopt(self, level: int, option: int, value: int) -> None:
        self.opts.append(option)

    def __enter__(self) -> _Socket:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def bind(self, addr: tuple[str, int]) -> None:
        self.bound.append(addr)
        if self.refuse:
            raise OSError(48, "Address already in use")


@pytest.mark.parametrize("refuse", [False, True])
def test_port_free_binds_on_all_interfaces_like_docker(
    monkeypatch: pytest.MonkeyPatch, refuse: bool
) -> None:
    mod = _doctor()
    monkeypatch.setattr(mod, "OS", "linux")
    bound: list[tuple[str, int]] = []
    opts: list[int] = []
    make_socket: Callable[..., _Socket] = lambda *a: _Socket(refuse, bound, opts)  # noqa: E731
    monkeypatch.setattr(mod.socket, "socket", make_socket)
    assert mod.port_free(8000) is not refuse
    assert bound == [("0.0.0.0", 8000)]  # noqa: S104 - where Docker publishes the port
    assert opts == [mod.socket.SO_REUSEADDR]  # a socket still closing after `make down` is free


def test_port_free_on_windows_never_reuses_a_port(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _doctor()
    monkeypatch.setattr(mod, "OS", "win32")
    opts: list[int] = []
    make_socket: Callable[..., _Socket] = lambda *a: _Socket(False, [], opts)  # noqa: E731
    monkeypatch.setattr(mod.socket, "socket", make_socket)
    assert mod.port_free(8000)
    assert opts == []


def test_a_windows_console_still_gets_the_marks(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252")  # PowerShell's default code page
    monkeypatch.setattr(doctor.sys, "stdout", console)
    assert doctor.main() == 0
    console.flush()
    assert "✓ Docker 27.3" in raw.getvalue().decode("utf-8")


def test_run_survives_a_missing_or_hung_command(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _doctor()

    def boom(*a: object, **k: object) -> None:
        raise subprocess.TimeoutExpired("docker", 20)

    monkeypatch.setattr(mod.subprocess, "run", boom)
    assert mod.run(["docker", "version"]) is None


def test_make_doctor_target_has_help() -> None:
    text = (ROOT / "Makefile").read_text()
    assert "\ndoctor:  ## " in text
    assert "scripts/doctor.py" in text
>>>>>>> upstream/main
