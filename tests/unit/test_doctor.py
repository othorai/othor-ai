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
    """A machine where everything passes: tools installed, daemon up, macOS, ports free, no .env."""
    mod = _doctor()
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env")  # never the developer's own .env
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


def test_dotenv_port_is_checked_and_named(doctor: ModuleType) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\nOTHOR_ERP_DB_PORT=3310\n")
    out = lines(doctor)
    assert "✓ Port 9000 (OTHOR_APP_PORT in .env) free for the app" in out
    assert "✓ Port 3310 (OTHOR_ERP_DB_PORT in .env) free for the sample MySQL" in out
    assert "✓ Port 8026 free for the test mailbox" in out  # not in .env: the default
    assert not any("Port 8000" in line for line in out)


@pytest.mark.parametrize(
    ("shell", "line"),
    [
        ("7000", "✓ Port 7000 (OTHOR_APP_PORT) free for the app"),
        ("", "✓ Port 8000 free for the app"),  # set but empty still hides .env
    ],
)
def test_shell_wins_over_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, shell: str, line: str
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n")
    monkeypatch.setenv("OTHOR_APP_PORT", shell)
    assert line in lines(doctor)


# Each expected value was checked against `docker compose config` (v5.8.1).
# None: the file doesn't set the variable.
@pytest.mark.parametrize(
    ("text", "value"),
    [
        (b"", None),
        (b"OTHOR_APP_PORT=9000", "9000"),
        (b"  OTHOR_APP_PORT =\t9000  \n", "9000"),
        (b"OTHOR_APP_PORT: 9000\n", "9000"),
        (b"export\tOTHOR_APP_PORT=9000\n", "9000"),
        (b'OTHOR_APP_PORT="9000"# note\n', "9000"),
        (b"OTHOR_APP_PORT='9000' # note\n", "9000"),
        (b'OTHOR_APP_PORT=" 9000 "\n', " 9000 "),
        (b"OTHOR_APP_PORT=9000 # note\n", "9000"),
        (b"OTHOR_APP_PORT=9000#x\n", "9000#x"),  # a comment needs a space before its #
        (b"OTHOR_APP_PORT=9000\t# x\n", "9000\t# x"),  # a tab doesn't count
        (b"OTHOR_APP_PORT= # x\n", "# x"),
        (b"  # OTHOR_APP_PORT=9000\n", None),
        (b"OTHOR_APP_PORT=\nOTHER=1\n", ""),
        (b"OTHOR_APP_PORT=9000\nOTHOR_APP_PORT=9100\n", "9100"),
        (b"OTHOR_APP_PORT=9000\nOTHOR_APP_PORT=\n", ""),
        (b"OTHOR_APP_PORT\n", None),  # no =: passed through from the shell
        (b"OTHOR_APP_PORT=9000\nOTHOR_APP_PORT", "9000"),
        (b"XOTHOR_APP_PORT=1\nOTHOR_APP_PORT_OLD=2\n", None),
        (b"A=1\r\nOTHOR_APP_PORT=9000\r\n", "9000"),
        (b"\xef\xbb\xbfOTHOR_APP_PORT=9000\n", "9000"),  # UTF-8 with a BOM
        (b"NAME=caf\xe9\nOTHOR_APP_PORT=9000\n", "9000"),  # not UTF-8
        (b"NAME=Let's go\nOTHOR_APP_PORT=9000\n", "9000"),
        (b'NAME="a\\"b"\nOTHOR_APP_PORT=9000\n', "9000"),
        (b'KEY="a\nOTHOR_APP_PORT=9000\nb"\n', None),  # inside a quoted value
        (b"KEY='a\nb'\nOTHOR_APP_PORT=9000\n", "9000"),
    ],
)
def test_dotenv_is_read_like_compose(text: bytes, value: str | None) -> None:
    assert _doctor().parse_dotenv(text).get("OTHOR_APP_PORT") == value


@pytest.mark.parametrize(
    ("text", "line"),
    [
        (b'OTHOR_APP_PORT=9000\n\nAPI_KEY="hunter2\n', 3),
        (b"# note\nhunter2 key=1\n", 2),
        (b'A="x\ny"\nhunter2!=1\n', 3),
        (b"=hunter2\n", 1),
        (b"export =hunter2\n", 1),  # export without a name
        (b"A=1\nexport\nB=hunter2\n", 2),
        (b"A=" + b" " * 20_000 + b'"hunter2', 1),  # slow if the pattern backtracks badly
        ("OTHOR_APP_PORT=9000\n".encode("utf-16"), 1),
    ],
)
def test_broken_dotenv_is_one_problem_and_never_shows_its_contents(
    doctor: ModuleType, text: bytes, line: int
) -> None:
    doctor.ENV_FILE.write_bytes(text)
    out = lines(doctor)
    assert f"✗ Docker Compose can't read line {line} of .env." in out
    assert not any("Port" in row for row in out)  # which ports it would use isn't known
    assert "hunter2" not in "\n".join(out)
    assert out[-1] == "1 problem found."


def test_unreadable_dotenv_is_one_problem(doctor: ModuleType) -> None:
    doctor.ENV_FILE.mkdir()
    out = lines(doctor)
    i = out.index("✗ .env can't be opened.")
    assert out[i + 1] == "    Check that it's a file you can read: ls -ld .env"
    assert out[-1] == "1 problem found."


def test_taken_dotenv_port_suggests_a_shell_override(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 9000)
    out = lines(doctor)
    i = out.index("✗ Port 9000 (OTHOR_APP_PORT in .env) is taken. Free it, or run:")
    assert out[i + 1] == "    OTHOR_APP_PORT=9080 make demo"  # the shell wins over .env


def test_bad_dotenv_port_is_fixed_in_dotenv(doctor: ModuleType) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=banana\n")
    out = lines(doctor)
    i = out.index("✗ OTHOR_APP_PORT='banana' in .env isn't a port number.")
    assert out[i + 1] == "    Set it in .env: OTHOR_APP_PORT=<1-65535>"


@pytest.mark.parametrize("value", ["$BASE_PORT", "${BASE_PORT:-9000}", '"${BASE_PORT}"'])
def test_dotenv_port_from_another_variable_asks_for_the_number(
    doctor: ModuleType, value: str
) -> None:
    doctor.ENV_FILE.write_text(f"BASE_PORT=9000\nOTHOR_APP_PORT={value}\n")
    out = lines(doctor)
    i = out.index("✗ OTHOR_APP_PORT in .env uses $, which make doctor can't work out.")
    assert out[i + 1] == "    Use the number itself in .env: OTHOR_APP_PORT=<1-65535>"


def test_same_port_in_shell_and_dotenv_is_set_twice(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_ERP_DB_PORT=9000\n")
    monkeypatch.setenv("OTHOR_APP_PORT", "9000")
    assert "✗ Port 9000 (OTHOR_ERP_DB_PORT in .env) is set twice." in lines(doctor)


@pytest.mark.parametrize("value", ["9²", "٩٠٠٠", " 9000 ", " ", "0", "65536"])
def test_bad_numbers_are_caught_in_dotenv_and_the_shell(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    doctor.ENV_FILE.write_text(f'OTHOR_APP_PORT="{value}"\n', encoding="utf-8")
    assert f"✗ OTHOR_APP_PORT={value!r} in .env isn't a port number." in lines(doctor)
    monkeypatch.setenv("OTHOR_APP_PORT", value)
    assert f"✗ OTHOR_APP_PORT={value!r} isn't a port number." in lines(doctor)


def test_dotenv_is_the_one_beside_the_compose_file() -> None:
    assert _doctor().ENV_FILE == ROOT / ".env"  # wherever doctor is run from
    assert (ROOT / "docker-compose.yml").is_file()


def test_the_dotenv_make_dev_creates_moves_no_ports() -> None:
    """Without a .env, `make demo` copies .env.example after doctor has run."""
    mod = _doctor()
    example = mod.parse_dotenv((ROOT / ".env.example").read_bytes())
    assert example["OTHOR_ENV"] == "dev"
    assert not {var for var, _, _ in mod.PORTS} & example.keys()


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
