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
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env")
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
    def __init__(
        self,
        refuse: bool | set[int],
        bound: list[tuple[str, int]],
        opts: list[int],
    ) -> None:
        self.refuse, self.bound, self.opts = refuse, bound, opts

    def setsockopt(self, level: int, option: int, value: int) -> None:
        self.opts.append(option)

    def __enter__(self) -> _Socket:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def bind(self, addr: tuple[str, int]) -> None:
        self.bound.append(addr)
        if self.refuse is True or (isinstance(self.refuse, set) and addr[1] in self.refuse):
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


def test_dotenv_absent_uses_defaults(doctor: ModuleType, tmp_path: Path) -> None:
    assert not (tmp_path / ".env").exists()
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    assert doctor.main() == 0
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]


def test_dotenv_empty_file_uses_defaults(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("", encoding="utf-8")
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    assert doctor.main() == 0
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]


def test_dotenv_single_override_from_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(mod, "OS", "darwin")
    monkeypatch.setattr(mod, "wsl_kind", lambda: "")
    monkeypatch.setattr(mod.shutil, "which", TOOLS.get)
    fake_run(monkeypatch, mod, VERSIONS)
    checked: list[int] = []
    monkeypatch.setattr(mod, "port_free", lambda port: checked.append(port) or True)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9001\n", encoding="utf-8")

    out = str(mod.report(mod.checks())).splitlines()
    assert checked == [9001, 8026, 1026, 5442, 5443, 3307]
    assert "✓ Port 9001 (OTHOR_APP_PORT) free for the app" in out


def test_dotenv_multiple_overrides_all_six_ports(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "OTHOR_APP_PORT=18000",
                "OTHOR_MAILPIT_PORT=18026",
                "OTHOR_SMTP_PORT=11026",
                "OTHOR_META_DB_PORT=15442",
                "OTHOR_SALES_DW_PORT=15443",
                "OTHOR_ERP_DB_PORT=13307",
            ]
        ),
        encoding="utf-8",
    )
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    out = lines(doctor)
    assert checked == [18000, 18026, 11026, 15442, 15443, 13307]
    assert "✓ Port 18000 (OTHOR_APP_PORT) free for the app" in out
    assert "✓ Port 13307 (OTHOR_ERP_DB_PORT) free for the sample MySQL" in out
    assert doctor.main() == 0


def test_dotenv_missing_variables_fall_back_to_defaults(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_ENV=dev\nOTHOR_SMTP_PORT=2026\nOTHOR_META_DB_PORT=\n",
        encoding="utf-8",
    )
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    out = lines(doctor)
    assert checked == [8000, 8026, 2026, 5442, 5443, 3307]
    assert "✓ Port 2026 (OTHOR_SMTP_PORT) free for the test mailbox's SMTP" in out
    assert "✓ Port 5442 free for the metadata Postgres" in out


def test_dotenv_comments_blank_lines_quotes_and_compose_syntax(
    doctor: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(
        "\ufeff"
        "# full-line comment\n"
        "\n"
        "   # indented comment\n"
        "export OTHOR_APP_PORT = 9001 # inline comment\n"
        'OTHOR_MAILPIT_PORT="9026" # quoted inline comment\n'
        "OTHOR_SMTP_PORT='9126'\n"
        "BASE_DB_PORT=9442\n"
        "OTHOR_META_DB_PORT=${BASE_DB_PORT}\n"
        "OTHOR_SALES_DW_PORT=9443\r\n"
        "OTHOR_ERP_DB_PORT= # empty before comment\n",
        encoding="utf-8",
    )
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    assert checked == []
    assert doctor.main() == 0
    assert checked == [9001, 9026, 9126, 9442, 9443, 3307]


def test_dotenv_last_duplicate_assignment_wins(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_APP_PORT=9001\nOTHOR_APP_PORT=9002\n",
        encoding="utf-8",
    )
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    assert doctor.main() == 0
    assert checked[0] == 9002


@pytest.mark.parametrize(
    "raw_value",
    ["abc", "0", "65536", "-1", "8000#comment", "#comment", "²"],
)
def test_dotenv_invalid_port_values(doctor: ModuleType, tmp_path: Path, raw_value: str) -> None:
    (tmp_path / ".env").write_text(f"OTHOR_APP_PORT={raw_value}\n", encoding="utf-8")
    out = lines(doctor)
    assert any("isn't a port number." in line for line in out)
    assert "    Set OTHOR_APP_PORT=<1-65535> in .env" in out
    assert doctor.main() == 1


def test_dotenv_duplicate_port_collision(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_APP_PORT=9500\nOTHOR_MAILPIT_PORT=9500\n",
        encoding="utf-8",
    )
    out = "\n".join(lines(doctor))
    assert "Port 9500 (OTHOR_MAILPIT_PORT) is set twice." in out
    assert doctor.main() == 1


@pytest.mark.parametrize(
    "entry",
    [
        "MALFORMED_LINE_WITHOUT_EQUALS\nOTHOR_APP_PORT=9010\n",
        "=9999\n123BAD=9999\nOTHOR_APP_PORT=9010\n",
    ],
)
def test_dotenv_ignores_malformed_non_assignment_lines(
    doctor: ModuleType, tmp_path: Path, entry: str
) -> None:
    (tmp_path / ".env").write_text(entry, encoding="utf-8")
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    assert doctor.main() == 0
    assert checked[0] == 9010


@pytest.mark.parametrize(
    "entry",
    [
        'OTHOR_APP_PORT="9010\n',
        "OTHOR_APP_PORT='9010\n",
        'OTHOR_APP_PORT="9010" trailing\n',
        "OTHOR_APP_PORT='9010' trailing\n",
    ],
)
def test_dotenv_malformed_quoted_port_fails_gracefully(
    doctor: ModuleType, tmp_path: Path, entry: str
) -> None:
    (tmp_path / ".env").write_text(entry, encoding="utf-8")
    out = "\n".join(lines(doctor))
    assert "isn't a port number." in out
    assert doctor.main() == 1


def test_dotenv_unreadable_or_invalid_utf8_fails_gracefully(
    doctor: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_bytes(b"\xff\xfeOTHOR_APP_PORT=9000\n")
    out = "\n".join(lines(doctor))
    assert "Couldn't read" in out
    assert doctor.main() == 1


def test_env_var_overrides_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_APP_PORT=9001\nOTHOR_MAILPIT_PORT=9026\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("OTHOR_APP_PORT", "9099")
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    out = lines(doctor)
    assert checked == [9099, 9026, 1026, 5442, 5443, 3307]
    assert "✓ Port 9099 (OTHOR_APP_PORT) free for the app" in out
    assert "✓ Port 9026 (OTHOR_MAILPIT_PORT) free for the test mailbox" in out


def test_empty_env_var_overrides_dotenv_with_default(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9001\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "")
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True
    out = lines(doctor)
    assert checked[0] == 8000
    assert "✓ Port 8000 free for the app" in out


def test_dotenv_taken_port_uses_mocked_socket_and_suggests_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(mod, "OS", "darwin")
    monkeypatch.setattr(mod, "wsl_kind", lambda: "")
    monkeypatch.setattr(mod.shutil, "which", TOOLS.get)
    fake_run(monkeypatch, mod, VERSIONS)
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env")
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9100\n", encoding="utf-8")

    bound: list[tuple[str, int]] = []
    opts: list[int] = []
    monkeypatch.setattr(mod.socket, "socket", lambda *a: _Socket({9100}, bound, opts))
    out = lines(mod)
    assert ("0.0.0.0", 9100) in bound  # noqa: S104 - where Docker publishes the port
    i = out.index("✗ Port 9100 (OTHOR_APP_PORT) is taken. Free it, or run:")
    assert out[i + 1] == "    OTHOR_APP_PORT=9180 make demo"
    assert mod.main() == 1


def test_default_ports_are_checked_exactly_once(doctor: ModuleType, tmp_path: Path) -> None:
    checked: list[int] = []
    doctor.port_free = lambda port: checked.append(port) or True

    out_no_env = lines(doctor)
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]
    assert sum("Port " in line for line in out_no_env) == 6
    assert doctor.main() == 0

    checked.clear()
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    out_with_env = lines(doctor)
    assert checked == [9000, 8026, 1026, 5442, 5443, 3307]
    assert sum("Port " in line for line in out_with_env) == 6
    assert doctor.main() == 0


@pytest.mark.parametrize(
    ("var", "port"),
    [
        ("OTHOR_APP_PORT", 18001),
        ("OTHOR_MAILPIT_PORT", 18027),
        ("OTHOR_SMTP_PORT", 11027),
        ("OTHOR_META_DB_PORT", 15444),
        ("OTHOR_SALES_DW_PORT", 15445),
        ("OTHOR_ERP_DB_PORT", 13308),
    ],
)
def test_dotenv_individual_port_override(
    doctor: ModuleType, tmp_path: Path, var: str, port: int
) -> None:
    (tmp_path / ".env").write_text(f"{var}={port}\n", encoding="utf-8")
    checked: list[int] = []
    doctor.port_free = lambda p: checked.append(p) or True
    out = lines(doctor)
    assert port in checked
    assert any(f"✓ Port {port} ({var}) free for " in line for line in out)
    assert doctor.main() == 0
