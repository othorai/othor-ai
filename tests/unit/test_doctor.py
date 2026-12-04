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
    """A machine where everything passes: tools installed, daemon up, macOS, ports free,
    and the .env it reads (none yet) in tmp_path."""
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


def test_dotenv_overrides_all_ports(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(
        "# OTHOR_APP_PORT=2000\r\n"
        "export OTHOR_APP_PORT = 9000 # use this port\r\n"
        "OTHOR_MAILPIT_PORT='9031'\r\n"
        'OTHOR_SMTP_PORT="9032" # "quoted comment"\r\n'
        "OTHOR_META_DB_PORT: 9033\r\n"
        "OTHOR_SALES_DW_PORT=9034\r\n"
        'UNRELATED="first line\r\nOTHOR_APP_PORT=9999\r\nlast line"\r\n'
        "OTHOR_ERP_DB_PORT=9035\r\n"
        "OTHOR_ERP_DB_PORT=9036\r\n",
        encoding="utf-8-sig",
    )
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert "✓ Port 9000 (OTHOR_APP_PORT from .env) free for the app" in lines(doctor)
    assert checked == [9000, 9031, 9032, 9033, 9034, 9036]


@pytest.mark.parametrize(
    ("shell", "shown"),
    [
        (None, "Port 9000 (OTHOR_APP_PORT from .env)"),
        ("9100", "Port 9100 (OTHOR_APP_PORT)"),
        ("", "Port 8000"),  # set but empty in the shell: Compose uses the default, not .env
    ],
)
def test_shell_values_win_even_when_empty(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    shell: str | None,
    shown: str,
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    if shell is not None:
        monkeypatch.setenv("OTHOR_APP_PORT", shell)
    assert f"✓ {shown} free for the app" in lines(doctor)


def test_empty_dotenv_values_use_defaults(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        'OTHOR_APP_PORT= # default\nOTHOR_MAILPIT_PORT=""\n', encoding="utf-8"
    )
    out = lines(doctor)
    assert "✓ Port 8000 free for the app" in out
    assert "✓ Port 8026 free for the test mailbox" in out


@pytest.mark.parametrize(
    "invalid",
    ["0", "65536", "8" * 4400, "²", "9000#comment", "9000\t# tab", '"9000', "${UNSET:?set it}"],
)
def test_bad_dotenv_values_fail_without_echoing_contents(
    doctor: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path, invalid: str
) -> None:
    (tmp_path / ".env").write_text(f"OTHOR_APP_PORT={invalid}\n", encoding="utf-8")
    assert doctor.main() == 1
    out = capsys.readouterr().out
    assert "✗ OTHOR_APP_PORT in .env isn't a port number." in out
    assert "Set OTHOR_APP_PORT=<1-65535> in .env" in out
    if len(invalid) > 1:
        assert invalid not in out


def test_duplicate_ports_from_file_and_shell(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9400\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_MAILPIT_PORT", "9400")
    out = lines(doctor)
    assert "✗ Port 9400 (OTHOR_MAILPIT_PORT) is set twice." in out


def test_unreadable_dotenv_fails_without_claiming_port_checks(
    doctor: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_bytes(bytes([255]))
    out = lines(doctor)
    assert "✗ Couldn't read .env; host ports were not checked." in out
    assert not any(line.startswith("✓ Port") for line in out)


def test_taken_override_does_not_suggest_another_configured_port(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9080\n", encoding="utf-8"
    )
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 9000)
    out = lines(doctor)
    assert "✗ Port 9000 (OTHOR_APP_PORT from .env) is taken. Free it, or run:" in out
    assert "    OTHOR_APP_PORT=9081 make demo" in out


def test_taken_top_port_does_not_try_invalid_fallbacks(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", "65535")

    def port_free(port: int) -> bool:
        assert 1 <= port <= 65535
        return port != 65535

    monkeypatch.setattr(doctor, "port_free", port_free)
    out = lines(doctor)
    assert "✗ Port 65535 (OTHOR_APP_PORT) is taken." in out
    assert (
        "    Free port 65535, or set OTHOR_APP_PORT to an unused port and run make doctor again."
        in out
    )


@pytest.mark.parametrize(
    ("dotenv", "port"),
    [
        ("BASE=9000\nOTHOR_APP_PORT=${BASE}\n", 9000),
        ("BASE=9000\nOTHOR_APP_PORT=$BASE\n", 9000),
        ('BASE=900\nOTHOR_APP_PORT="${BASE}1"\n', 9001),
        ("OTHOR_APP_PORT=${UNSET:-9002}\n", 9002),
        ("BASE=\nOTHOR_APP_PORT=${BASE:-9003}\n", 9003),
        ("BASE=\nOTHOR_APP_PORT=${BASE-9003}\n", 8000),  # set but empty: "-" keeps it
        ("BASE=1\nOTHOR_APP_PORT=${BASE:+9004}\n", 9004),
        ("OTHOR_APP_PORT=${FROM_SHELL}\nFROM_SHELL=1\n", 9005),  # the shell wins
        ("OTHOR_APP_PORT=${LATER}\nLATER=9000\n", 8000),  # only earlier lines count
    ],
)
def test_dotenv_values_are_interpolated_like_compose(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    dotenv: str,
    port: int,
) -> None:
    """Each case gives the port `docker compose config` publishes for the same .env."""
    monkeypatch.setenv("FROM_SHELL", "9005")
    (tmp_path / ".env").write_text(dotenv, encoding="utf-8")
    assert any(line.startswith(f"✓ Port {port} ") for line in lines(doctor))


def test_single_quotes_are_not_interpolated(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("BASE=9000\nOTHOR_APP_PORT='${BASE}'\n", encoding="utf-8")
    assert "✗ OTHOR_APP_PORT in .env isn't a port number." in lines(doctor)


@pytest.mark.parametrize("var", ["OTHOR_ERP_DB_PORT", "OTHOR_SALES_DW_PORT"])
def test_seed_port_only_in_dotenv_says_to_export_it(
    doctor: ModuleType, tmp_path: Path, var: str
) -> None:
    """`make seed` runs on the host and reads these ports from the shell, never from .env:
    Compose would move the database and seed would still connect to the old port."""
    (tmp_path / ".env").write_text(f"{var}=9300\n", encoding="utf-8")
    out = lines(doctor)
    i = out.index(f"✗ {var}=9300 is in .env, but make seed reads it only from your shell. Run:")
    assert out[i + 1] == f"    export {var}=9300"
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("dotenv", "shell"),
    [
        ("OTHOR_ERP_DB_PORT=9300\n", "9300"),  # exported too: seed sees it
        ("OTHOR_ERP_DB_PORT=3307\n", None),  # the default: seed falls back to the same port
        ("OTHOR_APP_PORT=9300\n", None),  # the app gets its port from Compose
    ],
)
def test_no_seed_warning_when_seed_would_find_the_port(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    dotenv: str,
    shell: str | None,
) -> None:
    (tmp_path / ".env").write_text(dotenv, encoding="utf-8")
    if shell is not None:
        monkeypatch.setenv("OTHOR_ERP_DB_PORT", shell)
    assert lines(doctor)[-1] == "All good. Run make demo."


def test_reads_the_env_next_to_the_compose_file_from_any_directory() -> None:
    mod = _doctor()
    assert mod.ENV_FILE == ROOT / ".env"
    assert (mod.ENV_FILE.parent / "docker-compose.yml").is_file()


def test_the_shipped_env_example_passes(doctor: ModuleType, tmp_path: Path) -> None:
    """`make dev` copies .env.example to .env, so its comments and spacing must parse."""
    (tmp_path / ".env").write_bytes((ROOT / ".env.example").read_bytes())
    assert lines(doctor)[-1] == "All good. Run make demo."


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
