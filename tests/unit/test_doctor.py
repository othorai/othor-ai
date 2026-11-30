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


def _doctor() -> ModuleType:
    spec = importlib.util.spec_from_file_location("doctor", ROOT / "scripts" / "doctor.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["doctor"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def doctor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """A machine where everything passes: tools installed, daemon up, macOS, ports free."""
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.delenv("WSL_INTEROP", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env", raising=False)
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


def _capture_ports(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    return checked


def test_default_ports_when_dotenv_is_missing(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert not (tmp_path / ".env").exists()
    checked = _capture_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]
    assert sum(line.startswith("✓ Port") for line in out) == 6
    assert out[-1] == "All good. Run make demo."


def test_all_six_dotenv_port_overrides_are_honoured(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Regression test: fails before the fix because doctor previously read only os.environ.
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "OTHOR_APP_PORT=9000",
                "OTHOR_MAILPIT_PORT=9026",
                "OTHOR_SMTP_PORT=1027",
                "OTHOR_META_DB_PORT=6442",
                "OTHOR_SALES_DW_PORT=6443",
                "OTHOR_ERP_DB_PORT=4307",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    checked = _capture_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert checked == [9000, 9026, 1027, 6442, 6443, 4307]
    assert "✓ Port 9000 (OTHOR_APP_PORT) free for the app" in out
    assert "✓ Port 4307 (OTHOR_ERP_DB_PORT) free for the sample MySQL" in out
    for var, _, _ in doctor.PORTS:
        assert var not in os.environ


def test_process_env_overrides_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9026\n", encoding="utf-8"
    )
    monkeypatch.setenv("OTHOR_APP_PORT", "9500")
    checked = _capture_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert checked == [9500, 9026, 1026, 5442, 5443, 3307]
    assert "✓ Port 9500 (OTHOR_APP_PORT) free for the app" in out
    assert "✓ Port 9026 (OTHOR_MAILPIT_PORT) free for the test mailbox" in out


def test_empty_process_env_uses_default_not_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Docker Compose evaluates ${OTHOR_APP_PORT:-8000} to 8000 when env var is explicitly empty.
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "")
    checked = _capture_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert checked[0] == 8000
    assert "✓ Port 8000 free for the app" in out


@pytest.mark.parametrize(
    "content",
    [
        "",
        "OTHOR_APP_PORT=\n",
        "OTHOR_APP_PORT=   \n",
        'OTHOR_APP_PORT=""\n',
        "OTHOR_APP_PORT=''\n",
        "OTHOR_APP_PORT= # use default\n",
    ],
)
def test_empty_dotenv_and_empty_values_use_defaults(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, content: str
) -> None:
    (tmp_path / ".env").write_text(content, encoding="utf-8")
    checked = _capture_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]
    assert "✓ Port 8000 free for the app" in out


def test_dotenv_syntax_comments_whitespace_quotes_and_unrelated_vars(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    content = (
        "\ufeff"
        "# full-line comment\r\n"
        "\r\n"
        "   # indented comment: OTHOR_APP_PORT=9999\r\n"
        "NOT_AN_ASSIGNMENT\r\n"
        "INVALID KEY=1234\r\n"
        "OTHOR_SECRET_KEY=change-me                # signs sessions and links\r\n"
        'UNRELATED_QUOTED="hello # world"\r\n'
        "OTHOR_APP_PORT = 9001 # inline comment\r\n"
        "OTHOR_APP_PORT = 9000   # later assignment wins\r\n"
        "  OTHOR_MAILPIT_PORT  =  '9026' # single-quoted with inline comment\r\n"
        'export OTHOR_SMTP_PORT = "1027" # export prefix and double-quoted\r\n'
        "OTHOR_META_DB_PORT=6442\t# tab before inline comment\r\n"
        'OTHOR_SALES_DW_PORT="6443"#comment right after quote\r\n'
        "OTHOR_ERP_DB_PORT='4307'#single comment right after quote\r\n"
    )
    (tmp_path / ".env").write_bytes(content.encode("utf-8"))
    checked = _capture_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert checked == [9000, 9026, 1027, 6442, 6443, 4307]
    assert out[-1] == "All good. Run make demo."


@pytest.mark.parametrize(
    "line",
    [
        "OTHOR_APP_PORT=abc",
        "OTHOR_APP_PORT=0",
        "OTHOR_APP_PORT=65536",
        "OTHOR_APP_PORT=-1",
        "OTHOR_APP_PORT=9000#comment",
        'OTHOR_APP_PORT="9000#x"',
        "OTHOR_APP_PORT='9000#x'",
        'OTHOR_APP_PORT=" 9000 "',
        "OTHOR_APP_PORT=' 9000 '",
        'OTHOR_APP_PORT="   "',
        "OTHOR_APP_PORT='   '",
        'OTHOR_APP_PORT="9000',
        "OTHOR_APP_PORT='9000",
        'OTHOR_APP_PORT="9000"extra',
        "OTHOR_APP_PORT=8000²",
    ],
)
def test_dotenv_invalid_and_out_of_range_ports(
    doctor: ModuleType, tmp_path: Path, line: str
) -> None:
    (tmp_path / ".env").write_text(f"{line}\n", encoding="utf-8")
    out = lines(doctor)
    assert any("isn't a port number." in entry for entry in out)
    assert "    Set OTHOR_APP_PORT=<1-65535> in .env" in out
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("dotenv_text", "env_override", "expected_msg"),
    [
        ("OTHOR_APP_PORT=8026\n", {}, "✗ Port 8026 is set twice."),
        (
            "OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9000\n",
            {},
            "✗ Port 9000 (OTHOR_MAILPIT_PORT) is set twice.",
        ),
        (
            "OTHOR_MAILPIT_PORT=9000\n",
            {"OTHOR_APP_PORT": "9000"},
            "✗ Port 9000 (OTHOR_MAILPIT_PORT) is set twice.",
        ),
    ],
)
def test_dotenv_duplicate_ports_are_rejected(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    dotenv_text: str,
    env_override: dict[str, str],
    expected_msg: str,
) -> None:
    (tmp_path / ".env").write_text(dotenv_text, encoding="utf-8")
    for k, v in env_override.items():
        monkeypatch.setenv(k, v)
    out = lines(doctor)
    assert expected_msg in out
    assert "    Give OTHOR_MAILPIT_PORT a port no other variable uses." in out
    assert doctor.main() == 1


def test_occupied_port_from_dotenv_reports_failure_and_remediation(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    taken = {9000, 9080}
    monkeypatch.setattr(doctor, "port_free", lambda port: port not in taken)
    out = lines(doctor)
    i = out.index("✗ Port 9000 (OTHOR_APP_PORT) is taken. Free it, or run:")
    assert out[i + 1] == "    OTHOR_APP_PORT=9081 make demo"
    assert out[-2] == "If Othor AI is already running, `make down` stops it and frees its ports."
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


def test_dotenv_is_read_once_per_checks_invocation(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    calls = 0
    real_load: Callable[[Path], dict[str, str]] = doctor.load_dotenv

    def counting_load(path: Path) -> dict[str, str]:
        nonlocal calls
        calls += 1
        return real_load(path)

    monkeypatch.setattr(doctor, "load_dotenv", counting_load)
    doctor.checks()
    assert calls == 1


def test_unreadable_dotenv_reports_clean_error(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_bytes(b"\xff\xfe\x00")
    out = lines(doctor)
    assert any(line.startswith("✗ Couldn't read .env:") for line in out)
    assert doctor.main() == 1
