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
def doctor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    """A machine where everything passes: tools installed, daemon up, macOS, ports free, and
    no .env (the tests never read the real one)."""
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


def checked_ports(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Replace the socket test with one that records which ports doctor asked about."""
    asked: list[int] = []

    def port_free(port: int) -> bool:
        asked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    return asked


def test_a_port_set_only_in_dotenv_is_checked(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    asked = checked_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert asked[0] == 9000
    assert "✓ Port 9000 (OTHOR_APP_PORT in .env) free for the app" in out


def test_a_shell_value_beats_dotenv_as_in_compose(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "9100")
    asked = checked_ports(doctor, monkeypatch)
    out = lines(doctor)
    assert asked[0] == 9100
    assert "✓ Port 9100 (OTHOR_APP_PORT) free for the app" in out


def test_no_dotenv_means_the_default_ports(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = checked_ports(doctor, monkeypatch)
    lines(doctor)
    assert asked == [8000, 8026, 1026, 5442, 5443, 3307]


def test_an_unreadable_dotenv_is_treated_as_missing(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.mkdir()  # reading a folder raises OSError
    asked = checked_ports(doctor, monkeypatch)
    lines(doctor)
    assert asked[0] == 8000


def test_other_dotenv_keys_are_not_host_ports(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # OTHOR_PUBLIC_PORT is the port in email links, not a port Docker publishes
    text = "OTHOR_PUBLIC_PORT=7000\nOTHOR_SECRET_KEY=hunter2\n"
    doctor.ENV_FILE.write_text(text, encoding="utf-8")
    asked = checked_ports(doctor, monkeypatch)
    out = "\n".join(lines(doctor))
    assert 7000 not in asked
    assert "hunter2" not in out


@pytest.mark.parametrize(
    "text",
    [
        "OTHOR_APP_PORT=9000",
        "OTHOR_APP_PORT = 9000",
        "export OTHOR_APP_PORT=9000",
        'OTHOR_APP_PORT="9000"',
        "OTHOR_APP_PORT='9000'",
        "OTHOR_APP_PORT=9000 # my port",
        'OTHOR_APP_PORT="9000" # my port',
        "\ufeffOTHOR_APP_PORT=9000",  # a BOM, as some Windows editors write
        "# OTHOR_APP_PORT=1234\n\nOTHOR_APP_PORT=9000\n",
        "OTHOR_APP_PORT=1234\nOTHOR_APP_PORT=9000\n",  # the last line wins, as in Compose
    ],
)
def test_dotenv_lines_are_read_like_compose(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    doctor.ENV_FILE.write_text(text, encoding="utf-8")
    asked = checked_ports(doctor, monkeypatch)
    lines(doctor)
    assert asked[0] == 9000


def test_a_bad_port_in_dotenv_says_where_to_fix_it(doctor: ModuleType) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=abc\n", encoding="utf-8")
    out = lines(doctor)
    i = out.index("✗ OTHOR_APP_PORT='abc' in .env isn't a port number.")
    assert out[i + 1] == "    Set OTHOR_APP_PORT in .env to a number from 1 to 65535."
    assert doctor.main() == 1


def test_a_port_used_twice_across_dotenv_and_defaults_is_caught(doctor: ModuleType) -> None:
    # 8000 is the app's default port
    doctor.ENV_FILE.write_text("OTHOR_MAILPIT_PORT=8000\n", encoding="utf-8")
    out = "\n".join(lines(doctor))
    assert "Port 8000 (OTHOR_MAILPIT_PORT in .env) is set twice." in out


def test_a_shell_variable_set_but_empty_means_the_default_not_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Compose: a variable set in the shell, even empty, wins, and ${VAR:-8000} gives 8000
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "")
    asked = checked_ports(doctor, monkeypatch)
    lines(doctor)
    assert asked[0] == 8000


def test_a_bad_shell_value_is_reported_even_when_dotenv_is_fine(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "abc")
    assert "✗ OTHOR_APP_PORT='abc' isn't a port number." in lines(doctor)


@pytest.mark.parametrize("value", ["", '""'])
def test_an_empty_dotenv_value_means_the_default(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={value}\n", encoding="utf-8")
    asked = checked_ports(doctor, monkeypatch)
    lines(doctor)
    assert asked[0] == 8000


@pytest.mark.parametrize("value", ["²", "٨٠٨٠"])  # str.isdigit() accepts these, int() does not
def test_non_ascii_digits_are_a_failed_check_not_a_traceback(
    doctor: ModuleType, value: str
) -> None:
    doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={value}\n", encoding="utf-8")
    assert f"✗ OTHOR_APP_PORT='{value}' in .env isn't a port number." in lines(doctor)
    assert doctor.main() == 1


@pytest.mark.parametrize("value", [" ", " 8000", "8000 "])
def test_a_padded_shell_value_is_not_silently_accepted(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    # Compose doesn't strip a shell value, so doctor must not pass what Compose would break on
    monkeypatch.setenv("OTHOR_APP_PORT", value)
    assert f"✗ OTHOR_APP_PORT={value!r} isn't a port number." in lines(doctor)


@pytest.mark.parametrize("value", ["0", "65536", "1" * 5000])
def test_out_of_range_or_huge_values_are_a_failed_check_not_a_traceback(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", value)
    assert any(line.startswith("✗ OTHOR_APP_PORT=") for line in lines(doctor))
    assert doctor.main() == 1


def test_a_dotenv_that_is_not_utf8_is_treated_as_missing(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_bytes(b"\xff\xfe\x00")  # e.g. a UTF-16 file from a Windows tool
    asked = checked_ports(doctor, monkeypatch)
    lines(doctor)
    assert asked[0] == 8000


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
