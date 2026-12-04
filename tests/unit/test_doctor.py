# SPDX-License-Identifier: Apache-2.0
"""`make doctor` (scripts/doctor.py): the preflight a first-time self-hoster runs before
`make demo`. No Docker needed: every subprocess call and socket is faked."""

from __future__ import annotations

import importlib.util
import io
import os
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


def _doctor(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("doctor", ROOT / "scripts" / "doctor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # dataclasses resolves annotations through sys.modules; monkeypatch puts it back afterwards.
    monkeypatch.setitem(sys.modules, "doctor", mod)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def doctor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """A machine where everything passes: tools installed, daemon up, macOS, ports free."""
    mod = _doctor(monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(mod, "__file__", str(tmp_path / "scripts" / "doctor.py"))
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


@pytest.mark.parametrize("empty_file", [False, True], ids=["missing-dotenv", "empty-dotenv"])
def test_everything_passes(
    doctor: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path, empty_file: bool
) -> None:
    if empty_file:
        (tmp_path / ".env").touch()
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
    mod = _doctor(monkeypatch)
    monkeypatch.setattr(mod, "OS", "linux")
    monkeypatch.setattr(mod.platform, "uname", lambda: type("U", (), {"release": release})())
    if interop:
        monkeypatch.setenv("WSL_INTEROP", interop)
    else:
        monkeypatch.delenv("WSL_INTEROP", raising=False)
    assert mod.wsl_kind() == kind


@pytest.mark.parametrize(
    ("shell", "label", "command"),
    [
        (None, "Port 8000", "OTHOR_APP_PORT=8081 make demo"),
        ("8000", "Port 8000 (OTHOR_APP_PORT in the shell)", "export OTHOR_APP_PORT=8081"),
    ],
)
def test_taken_port_suggests_a_free_override(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, shell: str | None, label: str, command: str
) -> None:
    if shell is not None:
        monkeypatch.setenv("OTHOR_APP_PORT", shell)
    taken = {8000, 8080}
    monkeypatch.setattr(doctor, "port_free", lambda port: port not in taken)
    out = lines(doctor)
    i = out.index(f"✗ {label} is taken. Free it, or run:")
    assert out[i + 1] == f"    {command}"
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
    assert "✓ Port 9000 (OTHOR_APP_PORT in the shell) free for the app" in out


def test_invalid_shell_port_fails_with_a_fix(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9100\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "synthetic-secret")
    assert doctor.main() == 1
    out = capsys.readouterr().out
    assert "✗ OTHOR_APP_PORT in the shell isn't a port number." in out
    assert "`unset OTHOR_APP_PORT` to use .env or the default" in out
    assert "synthetic-secret" not in out


def test_dotenv_resolves_all_six_ports(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    contents = (
        b"\xef\xbb\xbf  export OTHOR_APP_PORT = 9000 # app\r\n"
        b"# overrides\r\n\r\n"
        b"OTHOR_MAILPIT_PORT='8126' # inbox\r\n"
        b'OTHOR_SMTP_PORT="1126"# SMTP\r\n'
        b"export OTHOR_META_DB_PORT : 6442\r\n"
        b"OTHOR_SALES_DW_PORT=6443\r\n"
        b"OTHOR_ERP_DB_PORT=3407\r\n"
        b"UNRELATED='synthetic-secret\\'\r\nOTHOR_APP_PORT=9999\r\n'\r\n"
        b'OTHER_SETTING="synthetic-secret\r\nOTHOR_SMTP_PORT=9999\r\n" # ignored\r\n'
        b"UNQUOTED=synthetic-secret\rOTHOR_ERP_DB_PORT=9999\r\n"
    )
    dotenv = tmp_path / ".env"
    dotenv.write_bytes(contents)
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return port != 8000

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text("OTHOR_APP_PORT=9999\n", encoding="utf-8")
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(doctor, "port_free", port_free)
    monkeypatch.setenv("UNRELATED", "synthetic-shell-value")
    assert doctor.main() == 0
    assert checked == [9000, 8126, 1126, 6442, 6443, 3407]  # none of them a default
    assert "synthetic-secret" not in capsys.readouterr().out
    assert dotenv.read_bytes() == contents
    assert os.environ["UNRELATED"] == "synthetic-shell-value"
    assert all(var not in os.environ for var, _, _ in doctor.PORTS)


@pytest.mark.parametrize(
    ("file_value", "shell_value", "expected"),
    [
        ("9100", None, "9100 (OTHOR_APP_PORT in .env)"),
        ("${PORT}", "9200", "9200 (OTHOR_APP_PORT in the shell)"),
        ("9100", "", "8000"),
        ("", None, "8000"),
        ('""', None, "8000"),
    ],
)
def test_dotenv_precedence(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    file_value: str,
    shell_value: str | None,
    expected: str,
) -> None:
    (tmp_path / ".env").write_text(
        f"OTHOR_APP_PORT=9999\nOTHOR_APP_PORT={file_value}\nOTHOR_APP_PORT\n",
        encoding="utf-8",
    )
    if shell_value is not None:
        monkeypatch.setenv("OTHOR_APP_PORT", shell_value)
    out = lines(doctor)
    assert f"✓ Port {expected} free for the app" in out


@pytest.mark.parametrize(
    "value",
    [
        "synthetic-secret",
        "-1",
        "0",
        "65536",
        "²",
        "9" * 5000,
        "${OTHER:-9100}",
        '" 9100 "',
        "9100#text",
        "'91\n00'",
    ],
    ids=[
        "text",
        "negative",
        "zero",
        "overflow",
        "unicode",
        "long",
        "interpolation",
        "quoted-spaces",
        "literal-hash",
        "multiline",
    ],
)
def test_invalid_dotenv_ports_fail_with_a_fix(
    doctor: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    (tmp_path / ".env").write_text(f"OTHOR_APP_PORT={value}\n", encoding="utf-8")
    assert doctor.main() == 1
    out = capsys.readouterr().out
    assert "✗ OTHOR_APP_PORT in .env isn't a port number." in out
    assert "Set OTHOR_APP_PORT in .env to a literal port from 1 to 65535" in out
    assert "Port 8000" not in out
    assert "synthetic-secret" not in out


def test_dotenv_accepts_boundary_ports(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=0001\nOTHOR_ERP_DB_PORT=65535\n")
    out = lines(doctor)
    assert "✓ Port 1 (OTHOR_APP_PORT in .env) free for the app" in out
    assert "✓ Port 65535 (OTHOR_ERP_DB_PORT in .env) free for the sample MySQL" in out


@pytest.mark.parametrize(
    ("other_source", "setting"),
    [
        (".env", "OTHOR_MAILPIT_PORT in .env"),
        ("shell", "OTHOR_MAILPIT_PORT in the shell"),
        ("default", "OTHOR_MAILPIT_PORT"),
    ],
)
def test_dotenv_duplicate_ports(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    other_source: str,
    setting: str,
) -> None:
    contents = "OTHOR_APP_PORT=8026\n"
    if other_source == ".env":
        contents += "OTHOR_MAILPIT_PORT=8026\n"
    if other_source == "shell":
        monkeypatch.setenv("OTHOR_MAILPIT_PORT", "8026")
    (tmp_path / ".env").write_text(contents, encoding="utf-8")
    assert doctor.main() == 1
    out = capsys.readouterr().out
    assert "is set twice (also used by OTHOR_APP_PORT in .env)." in out
    assert f"    Give {setting} an unused port." in out


def test_occupied_configured_port_skips_reserved_and_unavailable_suggestions(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_APP_PORT=65535\nOTHOR_MAILPIT_PORT=65436\nOTHOR_SMTP_PORT=65534\n",
        encoding="utf-8",
    )
    checked: list[int] = []

    def port_free(port: int) -> bool:
        assert 1 <= port <= 65535
        checked.append(port)
        return port not in {65535, 65534, 65437}

    monkeypatch.setattr(doctor, "port_free", port_free)
    out = lines(doctor)
    assert checked[:3] == [65535, 65437, 65438]
    assert "✗ Port 65535 (OTHOR_APP_PORT in .env) is taken." in out
    assert "    Free it, or set OTHOR_APP_PORT=65438 in .env." in out
    assert "    Free it, or set OTHOR_SMTP_PORT=65439 in .env." in out


def test_occupied_port_without_a_free_suggestion(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor, "port_free", lambda port: not 8000 <= port < 8180)
    out = lines(doctor)
    assert "✗ Port 8000 is taken." in out
    assert "    Free it, or give OTHOR_APP_PORT an unused port." in out
    assert not any(line.startswith("    OTHOR_APP_PORT=") for line in out)


@pytest.mark.parametrize(
    ("contents", "fix"),
    [
        pytest.param(None, "Make sure .env is readable and saved as UTF-8.", id="unreadable"),
        pytest.param(b"\xff", "Make sure .env is readable and saved as UTF-8.", id="encoding"),
        pytest.param(b"UNRELATED='synthetic-secret", "Close the quoted value", id="unclosed"),
        pytest.param(
            b"OTHOR_APP_PORT 9100", "Use NAME=value in .env on line 1.", id="malformed-port"
        ),
        pytest.param(
            b"BAD KEY='synthetic-secret\nOTHOR_APP_PORT=9999\n'\n",
            "Use NAME=value in .env on line 1.",
            id="malformed-key",
        ),
    ],
)
def test_dotenv_read_failure(
    doctor: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    contents: bytes | None,
    fix: str,
) -> None:
    dotenv = tmp_path / ".env"
    if contents is None:
        dotenv.mkdir()
    else:
        dotenv.write_bytes(contents)
    assert doctor.main() == 1
    out = capsys.readouterr().out
    # The port values are unknowable, so say the checks were skipped rather than guess them.
    assert "✗ Couldn't read .env, so the six port checks were skipped." in out
    assert f"    {fix}" in out
    assert "synthetic-secret" not in out
    assert "✓ Port" not in out


@pytest.mark.parametrize(
    "contents",
    [
        b"UNRELATED='synthetic-secret' OTHOR_APP_PORT=9100\n",
        b"UNRELATED='synthetic-secret\n' OTHOR_APP_PORT=9100\n",
        b"UNRELATED='synthetic-secret' OTHOR_APP_PORT=9100 # app\n",
    ],
    ids=["one-line", "after-a-multiline-value", "then-a-comment"],
)
def test_dotenv_takes_a_second_assignment_on_a_line_like_compose(
    doctor: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], contents: bytes
) -> None:
    (tmp_path / ".env").write_bytes(contents)
    out = lines(doctor)
    assert "✓ Port 9100 (OTHOR_APP_PORT in .env) free for the app" in out
    assert "synthetic-secret" not in capsys.readouterr().out


class _Socket:
    def __init__(
        self,
        refuse: bool,
        bound: list[tuple[str, int]],
        opts: list[int],
        error: type[OSError] = OSError,
    ) -> None:
        self.refuse, self.bound, self.opts, self.error = refuse, bound, opts, error

    def setsockopt(self, level: int, option: int, value: int) -> None:
        self.opts.append(option)

    def __enter__(self) -> _Socket:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def bind(self, addr: tuple[str, int]) -> None:
        self.bound.append(addr)
        if self.refuse:
            raise self.error(48, "Address already in use")


@pytest.mark.parametrize("refuse", [False, True])
def test_port_free_binds_on_all_interfaces_like_docker(
    monkeypatch: pytest.MonkeyPatch, refuse: bool
) -> None:
    mod = _doctor(monkeypatch)
    monkeypatch.setattr(mod, "OS", "linux")
    bound: list[tuple[str, int]] = []
    opts: list[int] = []
    make_socket: Callable[..., _Socket] = lambda *a: _Socket(refuse, bound, opts)  # noqa: E731
    monkeypatch.setattr(mod.socket, "socket", make_socket)
    assert mod.port_free(8000) is not refuse
    assert bound == [("0.0.0.0", 8000)]  # noqa: S104 - where Docker publishes the port
    assert opts == [mod.socket.SO_REUSEADDR]  # a socket still closing after `make down` is free


def test_a_refused_bind_is_neither_free_nor_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _doctor(monkeypatch)
    monkeypatch.setattr(mod, "OS", "linux")
    monkeypatch.setattr(mod.socket, "socket", lambda *a: _Socket(True, [], [], PermissionError))
    assert mod.port_free(80) is None  # EACCES: not EADDRINUSE, and not proof it's free either


@pytest.mark.parametrize(
    ("shell", "setting"),
    [(False, "OTHOR_APP_PORT in .env"), (True, "OTHOR_APP_PORT in the shell")],
)
def test_a_port_we_may_not_bind_is_not_a_pass(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shell: bool,
    setting: str,
) -> None:
    """A refused bind says nothing about availability, and Docker may be rootless, so the check
    hasn't passed: report it and exit non-zero rather than guess either way."""
    if shell:
        monkeypatch.setenv("OTHOR_APP_PORT", "80")
    else:
        (tmp_path / ".env").write_text("OTHOR_APP_PORT=80\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "port_free", lambda port: None if port < 1024 else True)
    out = lines(doctor)
    i = out.index(f"✗ Port 80 ({setting}) couldn't be checked: this user may not bind it.")
    assert out[i + 1] == f"    Give {setting} a port this user can bind."
    assert not any("is taken" in line for line in out)  # not claimed occupied either
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


def test_a_port_we_may_not_bind_is_never_suggested_as_a_replacement(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9100\n", encoding="utf-8")
    refused = {9180, 9181}  # the first two candidates answer EACCES, not "free"
    monkeypatch.setattr(doctor, "port_free", lambda port: None if port in refused else port != 9100)
    out = lines(doctor)
    assert "    Free it, or set OTHOR_APP_PORT=9182 in .env." in out


def test_port_free_on_windows_never_reuses_a_port(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _doctor(monkeypatch)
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
    mod = _doctor(monkeypatch)

    def boom(*a: object, **k: object) -> None:
        raise subprocess.TimeoutExpired("docker", 20)

    monkeypatch.setattr(mod.subprocess, "run", boom)
    assert mod.run(["docker", "version"]) is None


def test_make_doctor_target_has_help() -> None:
    text = (ROOT / "Makefile").read_text()
    assert "\ndoctor:  ## " in text
    assert "scripts/doctor.py" in text
