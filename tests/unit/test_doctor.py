# SPDX-License-Identifier: Apache-2.0
"""`make doctor` (scripts/doctor.py): the preflight a first-time self-hoster runs before
`make demo`. No Docker needed: every subprocess call and socket is faked."""

from __future__ import annotations

import importlib.util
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
def doctor(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> ModuleType:
    """A machine where everything passes, with an isolated environment file."""
    mod = _doctor()
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env")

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


def test_export_prefix_is_read_from_env_file(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("export OTHOR_APP_PORT=9001\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)

    out = lines(doctor)

    assert checked[0] == 9001
    assert "✓ Port 9001 (OTHOR_APP_PORT) free for the app" in out


def test_invalid_utf8_env_file_falls_back_to_defaults(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_bytes(b"OTHOR_APP_PORT=\xff\n")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)

    out = lines(doctor)

    assert checked[0] == 8000
    assert "✓ Port 8000 free for the app" in out


def test_empty_env_value_uses_default(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OTHOR_APP_PORT=\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda port: checked.append(port) or True)

    out = lines(doctor)

    assert checked[0] == 8000
    assert "✓ Port 8000 free for the app" in out


def test_empty_environment_variable_uses_default(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OTHOR_APP_PORT=9001\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)
    monkeypatch.setenv("OTHOR_APP_PORT", "")

    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda port: checked.append(port) or True)

    out = lines(doctor)

    assert checked[0] == 8000
    assert "✓ Port 8000 free for the app" in out


@pytest.mark.parametrize("value", ["0", "70000"])
def test_out_of_range_env_file_ports_are_rejected(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    value: str,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"OTHOR_APP_PORT={value}\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    out = "\n".join(lines(doctor))

    assert f"OTHOR_APP_PORT={value!r} isn't a port number." in out
    assert doctor.main() == 1


def test_duplicate_env_keys_use_last_value(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "OTHOR_APP_PORT=9001\nOTHOR_APP_PORT=9002\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda port: checked.append(port) or True)

    out = lines(doctor)

    assert checked[0] == 9002
    assert 9001 not in checked
    assert "✓ Port 9002 (OTHOR_APP_PORT) free for the app" in out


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


def test_env_file_overrides_are_honoured(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "OTHOR_APP_PORT=9001\nOTHOR_ERP_DB_PORT: 3311\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    checked: list[int] = []

    def fake_port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", fake_port_free)

    lines(doctor)

    assert checked == [9001, 8026, 1026, 5442, 5443, 3311]


def test_shell_environment_takes_precedence_over_env_file(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OTHOR_APP_PORT=9001\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)
    monkeypatch.setenv("OTHOR_APP_PORT", "9002")

    checked: list[int] = []

    def fake_port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", fake_port_free)

    lines(doctor)

    assert checked[0] == 9002


@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ("abc", "isn't a port number"),
        ("8026", "is set twice"),
    ],
)
def test_bad_env_file_overrides(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    value: str,
    problem: str,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"OTHOR_APP_PORT={value}\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    out = "\n".join(lines(doctor))

    assert problem in out


def test_missing_env_file_uses_default_ports(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    checked: list[int] = []

    def fake_port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", fake_port_free)

    lines(doctor)

    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]


def test_read_env_file_parses_compose_syntax_and_interpolates(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# full-line comment\n"
        "\n"
        "export\tOTHOR_APP_PORT = 18081 # inline comment=ignored\n"
        "OTHOR_ERP_DB_PORT: 18082 # colon comment=ignored\n"
        "OTHOR_SMTP_PORT='18083'\n"
        'OTHOR_MAILPIT_PORT="${BASE_PORT}" # quoted comment\n'
        "BASE_PORT=18084\n"
        "OTHOR_META_DB_PORT=${BASE_PORT}\n"
        "OTHOR_SALES_DW_PORT=$BASE_PORT\n"
        "LITERAL_VALUE='${BASE_PORT}'\n"
        "DEFAULT_VALUE=${MISSING_PORT:-18085}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)
    monkeypatch.delenv("BASE_PORT", raising=False)
    monkeypatch.delenv("MISSING_PORT", raising=False)

    values = doctor.read_env_file()

    assert values["OTHOR_APP_PORT"] == "18081"
    assert values["OTHOR_ERP_DB_PORT"] == "18082"
    assert values["OTHOR_SMTP_PORT"] == "18083"
    assert values["OTHOR_MAILPIT_PORT"] == ""  # BASE_PORT is defined later
    assert values["OTHOR_META_DB_PORT"] == "18084"
    assert values["OTHOR_SALES_DW_PORT"] == "18084"
    assert values["LITERAL_VALUE"] == "${BASE_PORT}"
    assert values["DEFAULT_VALUE"] == "18085"


def test_read_env_file_accepts_utf8_bom(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_bytes(b"\xef\xbb\xbfOTHOR_APP_PORT=9001\n")
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)

    assert doctor.read_env_file()["OTHOR_APP_PORT"] == "9001"


def test_checks_reads_env_file_once(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = doctor.read_env_file
    calls = 0

    def read_once() -> dict[str, str]:
        nonlocal calls
        calls += 1
        return original()

    monkeypatch.setattr(doctor, "read_env_file", read_once)

    lines(doctor)

    assert calls == 1


def test_read_env_file_uses_shell_environment_for_references(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "BASE_PORT=18084\nOTHOR_APP_PORT=${BASE_PORT}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(doctor, "ENV_FILE", env_file)
    monkeypatch.setenv("BASE_PORT", "18086")

    assert doctor.read_env_file()["OTHOR_APP_PORT"] == "18086"
