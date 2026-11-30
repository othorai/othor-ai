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
    and no .env file (never the real one in the checkout)."""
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


# --- port overrides from the project's .env file (the shell still wins, as in Compose) ---


def write_env(doctor: ModuleType, content: str | bytes) -> None:
    data = content.encode() if isinstance(content, str) else content
    doctor.ENV_FILE.write_bytes(data)


def port_lines(doctor: ModuleType) -> list[str]:
    return [line for line in lines(doctor) if "Port " in line]


def checked_ports(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    doctor.checks()
    return checked


def test_env_file_is_the_one_in_the_project_root() -> None:
    assert _doctor().ENV_FILE == ROOT / ".env"  # the directory `docker compose` reads it from


@pytest.mark.parametrize("content", [None, "", "\n\n", "# only a comment\n"])
def test_no_usable_env_file_means_the_default_ports(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, content: str | None
) -> None:
    if content is not None:
        write_env(doctor, content)
    assert checked_ports(doctor, monkeypatch) == [8000, 8026, 1026, 5442, 5443, 3307]
    assert doctor.main() == 0


@pytest.mark.parametrize(
    "content",
    [
        "OTHOR_APP_PORT=9000\n",
        "OTHOR_APP_PORT = 9000\n",
        "  OTHOR_APP_PORT=9000  \n",
        'OTHOR_APP_PORT="9000"\n',
        "OTHOR_APP_PORT='9000'\n",
        "export OTHOR_APP_PORT=9000\n",
        "OTHOR_APP_PORT=9000 # the app\n",
        'OTHOR_APP_PORT="9000" # the app\n',
        "OTHOR_APP_PORT=9000\r\n",
        "# ports\n\nOTHOR_APP_PORT=9000\nOTHER=1\n",
        b"\xef\xbb\xbfOTHOR_APP_PORT=9000\n",  # a BOM, as some Windows editors add
    ],
)
def test_env_file_override_is_honoured(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, content: str | bytes
) -> None:
    write_env(doctor, content)
    assert checked_ports(doctor, monkeypatch)[0] == 9000
    assert "✓ Port 9000 (OTHOR_APP_PORT in .env) free for the app" in lines(doctor)


def test_all_six_variables_can_come_from_env_file(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(
        doctor,
        "OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9001\nOTHOR_SMTP_PORT=9002\n"
        "OTHOR_META_DB_PORT=9003\nOTHOR_SALES_DW_PORT=9004\nOTHOR_ERP_DB_PORT=9005\n",
    )
    assert checked_ports(doctor, monkeypatch) == [9000, 9001, 9002, 9003, 9004, 9005]
    assert sum("in .env) free" in line for line in lines(doctor)) == 6


@pytest.mark.parametrize(
    "content",
    [
        "# OTHOR_APP_PORT=9000\n",  # commented out
        "OTHOR_APP_PORT\n",  # no value, so not an assignment
        "OTHOR_APP_PORT=\n",  # empty: Compose falls back to the default
        "OTHOR_APP_PORT=   \n",
        "OTHOR_PUBLIC_PORT=9000\nPOSTGRES_PORT=1\n",  # other variables don't matter
        "NOT_OTHOR_APP_PORT=9000\n",
        "=9000\n",
    ],
)
def test_lines_that_set_no_port_are_ignored(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, content: str
) -> None:
    write_env(doctor, content)
    assert checked_ports(doctor, monkeypatch)[0] == 8000
    assert "✓ Port 8000 free for the app" in lines(doctor)


def test_the_last_duplicate_in_env_file_wins(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=9000\nOTHOR_APP_PORT=9100\n")
    assert checked_ports(doctor, monkeypatch)[0] == 9100


def test_a_hash_without_a_space_is_part_of_the_value(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=9000#app\n")  # Compose reads it this way too
    assert "✗ OTHOR_APP_PORT in .env='9000#app' isn't a port number." in lines(doctor)


def test_shell_variable_beats_env_file(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    write_env(doctor, "OTHOR_APP_PORT=9000\n")
    monkeypatch.setenv("OTHOR_APP_PORT", "7000")
    assert checked_ports(doctor, monkeypatch)[0] == 7000
    out = lines(doctor)
    assert "✓ Port 7000 (OTHOR_APP_PORT) free for the app" in out  # not labelled ".env"


def test_empty_shell_variable_still_beats_env_file(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=9000\n")
    monkeypatch.setenv("OTHOR_APP_PORT", "")  # `${OTHOR_APP_PORT:-8000}` then gives 8000
    assert checked_ports(doctor, monkeypatch)[0] == 8000


def test_an_invalid_shell_variable_is_reported_even_when_env_file_is_fine(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=9000\n")
    monkeypatch.setenv("OTHOR_APP_PORT", "abc")
    out = lines(doctor)
    assert "✗ OTHOR_APP_PORT='abc' isn't a port number." in out
    assert "    export OTHOR_APP_PORT=<1-65535>" in out


@pytest.mark.parametrize(
    "value", ["abc", "0", "65536", "70000", "-1", "80 80", "80.5", "${BASE}", "²", "٣٣"]
)
def test_bad_port_in_env_file_points_at_the_file(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    write_env(doctor, f"OTHOR_ERP_DB_PORT={value}\n")
    out = lines(doctor)
    assert f"✗ OTHOR_ERP_DB_PORT in .env={value!r} isn't a port number." in out
    assert (
        "    Edit .env: set OTHOR_ERP_DB_PORT to a number from 1 to 65535, or delete that line."
        in out
    )
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


@pytest.mark.parametrize("value", ["1", "65535"])
def test_the_edges_of_the_port_range_are_accepted(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    write_env(doctor, f"OTHOR_APP_PORT={value}\n")
    assert checked_ports(doctor, monkeypatch)[0] == int(value)


def test_env_file_port_that_is_taken_gets_a_working_fix(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=9000\n")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 9000)
    out = lines(doctor)
    i = out.index("✗ Port 9000 (OTHOR_APP_PORT in .env) is taken. Free it, or run:")
    assert out[i + 1] == "    OTHOR_APP_PORT=9080 make demo"  # a shell override beats .env
    assert out[-1] == "1 problem found."


def test_env_file_port_that_clashes_with_another_default_is_caught(
    doctor: ModuleType,
) -> None:
    write_env(doctor, "OTHOR_MAILPIT_PORT=8000\n")  # the app's default port
    out = lines(doctor)
    assert "✗ Port 8000 (OTHOR_MAILPIT_PORT in .env) is set twice." in out
    assert doctor.main() == 1


@pytest.mark.parametrize("content", [b"\xff\xfe\x00bad", None])
def test_unreadable_env_file_is_treated_as_missing(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, content: bytes | None
) -> None:
    if content is None:
        doctor.ENV_FILE.mkdir()  # a directory where the file should be: read_text raises OSError
    else:
        write_env(doctor, content)  # not UTF-8
    assert checked_ports(doctor, monkeypatch) == [8000, 8026, 1026, 5442, 5443, 3307]
    assert doctor.main() == 0


def test_env_file_is_read_once_and_never_changed(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=9000\n")
    before = doctor.ENV_FILE.read_bytes()
    reads: list[str] = []
    real_read_text = Path.read_text

    def counting_read_text(self: Path, *args: object, **kwargs: object) -> str:
        reads.append(self.name)
        return real_read_text(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", counting_read_text)
    doctor.checks()
    assert reads == [".env"]
    assert doctor.ENV_FILE.read_bytes() == before
