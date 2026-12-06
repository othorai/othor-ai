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
    """A machine where everything passes: tools installed, daemon up, macOS, ports free, and no
    .env (never the checkout's own: tests write theirs in a temporary directory)."""
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env")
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


def checked_ports(mod: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Run the checks with every port free; the ports they tried to bind, in order."""
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(mod, "port_free", port_free)
    mod.checks()
    return checked


def write_env(mod: ModuleType, text: str) -> None:
    Path(mod.ENV_FILE).write_text(text, encoding="utf-8")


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


def test_env_file_is_the_one_docker_compose_reads() -> None:
    assert _doctor().ENV_FILE == ROOT / ".env"  # beside docker-compose.yml, where make runs


def test_without_env_file_the_defaults_are_checked(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not doctor.ENV_FILE.exists()
    assert checked_ports(doctor, monkeypatch) == [8000, 8026, 1026, 5442, 5443, 3307]
    assert doctor.main() == 0


def test_env_file_overrides_are_honoured(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(
        doctor,
        "OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9026\nOTHOR_SMTP_PORT=2026\n"
        "OTHOR_META_DB_PORT=6442\nOTHOR_SALES_DW_PORT=6443\nOTHOR_ERP_DB_PORT=4307\n",
    )
    assert checked_ports(doctor, monkeypatch) == [9000, 9026, 2026, 6442, 6443, 4307]
    out = lines(doctor)
    assert "✓ Port 9000 (OTHOR_APP_PORT in .env) free for the app" in out
    assert "✓ Port 4307 (OTHOR_ERP_DB_PORT in .env) free for the sample MySQL" in out


def test_one_env_file_override_leaves_the_other_defaults(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the .env `make dev` copies from .env.example has other settings, OTHOR_PUBLIC_PORT among them
    write_env(doctor, "OTHOR_ENV=dev\nOTHOR_PUBLIC_PORT=8000\nOTHOR_ERP_DB_PORT=3310\n")
    assert checked_ports(doctor, monkeypatch) == [8000, 8026, 1026, 5442, 5443, 3310]


@pytest.mark.parametrize(
    ("shell", "port"),
    [("9000", 9000), ("", 8000)],  # an empty shell variable still beats .env: the default
)
def test_the_shell_beats_env_file_as_in_docker_compose(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, shell: str, port: int
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=8080\n")
    monkeypatch.setenv("OTHOR_APP_PORT", shell)
    assert checked_ports(doctor, monkeypatch)[0] == port


# Each line as `docker compose config` reads it (Compose 2.40): OTHOR_APP_PORT's value, or None
@pytest.mark.parametrize(
    ("line", "value"),
    [
        ("OTHOR_APP_PORT=8080", "8080"),
        ("export OTHOR_APP_PORT=8080", "8080"),
        ("export\tOTHOR_APP_PORT=8080", "8080"),
        ("  OTHOR_APP_PORT = 8080  ", "8080"),
        ('OTHOR_APP_PORT="8080"', "8080"),
        ("OTHOR_APP_PORT='8080'", "8080"),
        ("OTHOR_APP_PORT=8080 # the app", "8080"),
        ('OTHOR_APP_PORT="8080" # the app', "8080"),
        ("OTHOR_APP_PORT=8080#x", "8080#x"),  # no space before #: not a comment
        ("OTHOR_APP_PORT: 8080", "8080"),
        ("OTHOR_APP_PORT=", ""),
        ("# OTHOR_APP_PORT=8080", None),
        ("   # OTHOR_APP_PORT=8080", None),
        ("OTHOR_APP_PORT", None),  # no value: Compose takes it from the shell, if anywhere
        ("", None),
    ],
)
def test_env_file_lines_read_as_docker_compose_reads_them(
    tmp_path: Path, line: str, value: str | None
) -> None:
    path = tmp_path / ".env"
    path.write_text(f"OTHOR_ENV=dev\n{line}\n", encoding="utf-8")
    assert _doctor().read_env(path).get("OTHOR_APP_PORT") == value


def test_env_file_from_windows_with_bom_crlf_and_a_repeated_key(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_bytes(
        b"\xef\xbb\xbfOTHOR_APP_PORT=8080\r\nOTHOR_SMTP_PORT=2026\r\nOTHOR_SMTP_PORT=2027\r\n"
    )
    # the BOM doesn't hide the first key, and the later line wins
    assert _doctor().read_env(path) == {"OTHOR_APP_PORT": "8080", "OTHOR_SMTP_PORT": "2027"}


def test_env_example_reads_cleanly() -> None:
    settings = _doctor().read_env(ROOT / ".env.example")
    assert settings["OTHOR_SECRET_KEY"] == "change-me"  # its ` # signs sessions…` dropped
    assert not any(var in settings for var, _, _ in _doctor().PORTS)


@pytest.mark.parametrize(
    ("line", "value"),
    [
        *[(v, v) for v in ["abc", "0", "70000", "-1", "8o8o", "²"]],
        ("8080#x", "8080#x"),  # Compose: invalid hostPort
        ("'  8099  '", "  8099  "),  # Compose keeps quoted spaces: invalid hostPort
        ('"8095', '"8095'),  # an unclosed quote: Compose can't read the file
    ],
)
def test_bad_port_in_env_file_says_where_to_fix_it(
    doctor: ModuleType, line: str, value: str
) -> None:
    write_env(doctor, f"OTHOR_APP_PORT={line}\n")
    out = lines(doctor)
    i = out.index(f"✗ OTHOR_APP_PORT={value!r} in .env isn't a port number. Change that line to:")
    assert out[i + 1] == "    OTHOR_APP_PORT=<1-65535>"
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


def test_empty_port_in_env_file_means_the_default(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=\n")
    assert checked_ports(doctor, monkeypatch)[0] == 8000  # `${OTHOR_APP_PORT:-8000}`
    assert "✓ Port 8000 free for the app" in lines(doctor)


def test_taken_port_from_env_file_is_named_with_where_it_was_set(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_env(doctor, "OTHOR_APP_PORT=8080\n")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 8080)
    out = lines(doctor)
    i = out.index("✗ Port 8080 (OTHOR_APP_PORT in .env) is taken. Free it, or run:")
    # never the taken 8080 again; the shell beats .env, and `make seed` reads only the shell
    assert out[i + 1] == "    OTHOR_APP_PORT=8160 make demo"
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


def test_env_file_port_used_twice(doctor: ModuleType) -> None:
    write_env(doctor, "OTHOR_MAILPIT_PORT=8000\n")
    assert "✗ Port 8000 (OTHOR_MAILPIT_PORT in .env) is set twice." in lines(doctor)


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (lambda p: p.write_bytes(b"OTHOR_APP_PORT=\xff8080\n"), "it isn't UTF-8 text"),
        (lambda p: p.mkdir(), ""),  # a folder called .env: the OS says why
    ],
)
def test_unreadable_env_file_is_a_problem_not_a_traceback(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    make: Callable[[Path], object],
    why: str,
) -> None:
    make(doctor.ENV_FILE)
    out = lines(doctor)
    assert out[-1] == "1 problem found."
    problem = next(line for line in out if line.startswith("✗"))
    assert problem.startswith(f"✗ .env can't be read ({why}")
    assert problem.endswith("so the port overrides in it weren't checked.")
    assert checked_ports(doctor, monkeypatch) == [8000, 8026, 1026, 5442, 5443, 3307]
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
