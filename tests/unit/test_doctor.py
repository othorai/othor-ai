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
    monkeypatch.chdir(tmp_path)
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


PORT_KEYS = (
    "OTHOR_APP_PORT",
    "OTHOR_MAILPIT_PORT",
    "OTHOR_SMTP_PORT",
    "OTHOR_META_DB_PORT",
    "OTHOR_SALES_DW_PORT",
    "OTHOR_ERP_DB_PORT",
)
DEFAULT_PORTS = [8000, 8026, 1026, 5442, 5443, 3307]


@pytest.fixture
def checked_ports(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        assert 1 <= port <= 65535
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    return checked


@pytest.mark.parametrize("contents", [None, "", "\n # only comments\n"])
def test_env_without_overrides_uses_defaults(
    doctor: ModuleType, checked_ports: list[int], contents: str | None
) -> None:
    if contents is not None:
        Path(".env").write_text(contents)
    assert doctor.main() == 0
    assert checked_ports == DEFAULT_PORTS


def test_env_overrides_all_six_ports(doctor: ModuleType, checked_ports: list[int]) -> None:
    expected = [18000, 18026, 11026, 15442, 15443, 13307]
    Path(".env").write_text(
        "\n".join(f"{key}={port}" for key, port in zip(PORT_KEYS, expected, strict=True))
    )
    assert doctor.main() == 0
    assert checked_ports == expected


@pytest.mark.parametrize("index", range(6))
@pytest.mark.parametrize("shell", [None, "19000", "", " 19000 ", " "])
def test_env_shell_precedence(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    checked_ports: list[int],
    index: int,
    shell: str | None,
) -> None:
    key = PORT_KEYS[index]
    Path(".env").write_text(f"{key}=18000\n")
    if shell is not None:
        monkeypatch.setenv(key, shell)
    expected = DEFAULT_PORTS.copy()
    if shell is None:
        expected[index] = 18000
    elif shell.strip():
        expected[index] = int(shell)
    assert doctor.main() == 0
    assert checked_ports == expected


@pytest.mark.parametrize(
    ("assignment", "port"),
    [
        (" = 9000 # comment", 9000),
        ("\t=\t9000\t# comment", 9000),
        ('="9000" # comment', 9000),
        ("='9000'#comment", 9000),
        ("=09000", 9000),
        (": 9000", 9000),
        (":9000", 9000),
        ("=", 8000),
        ("=''", 8000),
        ('="" # comment', 8000),
        ("=1", 1),
        ("=65535", 65535),
    ],
)
def test_env_literal_syntax(
    doctor: ModuleType, checked_ports: list[int], assignment: str, port: int
) -> None:
    Path(".env").write_text(f"  OTHOR_APP_PORT{assignment}\n")
    assert doctor.main() == 0
    assert checked_ports == [port, *DEFAULT_PORTS[1:]]


def test_env_export_bom_and_crlf(doctor: ModuleType, checked_ports: list[int]) -> None:
    Path(".env").write_bytes(b"\xef\xbb\xbf# comment\r\nexport OTHOR_APP_PORT = '9000'\r\n")
    assert doctor.main() == 0
    assert checked_ports == [9000, *DEFAULT_PORTS[1:]]


@pytest.mark.parametrize("first", ["9001", "invalid", "${BASE_PORT}"])
def test_env_last_assignment_wins(doctor: ModuleType, checked_ports: list[int], first: str) -> None:
    Path(".env").write_text(f"OTHOR_APP_PORT={first}\nOTHOR_APP_PORT=9000\n")
    assert doctor.main() == 0
    assert checked_ports == [9000, *DEFAULT_PORTS[1:]]


@pytest.mark.parametrize("source", ["file", "shell"])
@pytest.mark.parametrize(
    "value",
    ["private-value", "-1", "0", "65536", "1.5", "+9000", "²", "９０００", "9" * 5000],
    ids=[
        "text",
        "negative",
        "zero",
        "too-large",
        "fraction",
        "plus",
        "superscript",
        "unicode",
        "too-long",
    ],
)
def test_invalid_selected_port_is_private_and_never_probed(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    checked_ports: list[int],
    capsys: pytest.CaptureFixture[str],
    source: str,
    value: str,
) -> None:
    Path(".env").write_text(f"OTHOR_APP_PORT=9000\nOTHOR_APP_PORT={value}\n")
    if source == "shell":
        Path(".env").write_text("OTHOR_APP_PORT=9000\n")
        monkeypatch.setenv("OTHOR_APP_PORT", value)
    assert doctor.main() == 1
    output = capsys.readouterr().out
    assert "OTHOR_APP_PORT isn't a port number" in output
    assert "literal decimal number from 1 to 65535" in output
    assert f"={value}" not in output
    assert "private-value" not in output
    assert checked_ports == DEFAULT_PORTS[1:]


@pytest.mark.parametrize(
    "value",
    [
        '" 9000 "',
        "9000#note",
        " # note",
        '80"80"',
        r"80\80",
        '"9000\\n"',
        "${BASE_PORT}",
        "$BASE_PORT",
        "$(touch sentinel)",
    ],
)
def test_env_nonliteral_port_requires_a_literal_override(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    checked_ports: list[int],
    capsys: pytest.CaptureFixture[str],
    value: str,
) -> None:
    Path(".env").write_text(f"BASE_PORT=9000\nOTHOR_APP_PORT={value}\n")
    assert doctor.main() == 1
    assert checked_ports == DEFAULT_PORTS[1:]
    assert "does not expand variables or decode escapes" in capsys.readouterr().out
    assert not Path("sentinel").exists()
    monkeypatch.setenv("OTHOR_APP_PORT", "9100")
    checked_ports.clear()
    assert doctor.main() == 0
    assert checked_ports == [9100, *DEFAULT_PORTS[1:]]


@pytest.mark.parametrize("other", ["file", "shell", "default"])
def test_env_duplicate_effective_ports(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    checked_ports: list[int],
    capsys: pytest.CaptureFixture[str],
    other: str,
) -> None:
    port = 8026 if other == "default" else 9000
    contents = f"OTHOR_APP_PORT=0{port}\n"
    if other == "file":
        contents += "OTHOR_MAILPIT_PORT=9000\n"
    elif other == "shell":
        monkeypatch.setenv("OTHOR_MAILPIT_PORT", "9000")
    Path(".env").write_text(contents)
    assert doctor.main() == 1
    assert "is set twice" in capsys.readouterr().out
    assert checked_ports == [port, *DEFAULT_PORTS[2:]]


def test_env_ignores_unrelated_values_without_mutating_environment(
    doctor: ModuleType, checked_ports: list[int]
) -> None:
    Path(".env").write_text(
        'PATH=/not/a/tool/path\nWSL_INTEROP=fake\nOTHOR_SECRET_KEY="private # value"\n'
        'OTHOR_MODEL_API_KEY=\nOTHER="${UNSET}\\n\\"quoted\\""\nOTHOR_APP_PORT=9000\n'
    )
    before = dict(os.environ)
    assert doctor.main() == 0
    assert checked_ports == [9000, *DEFAULT_PORTS[1:]]
    assert dict(os.environ) == before


@pytest.mark.parametrize(
    "bad_line",
    [
        "OTHOR_APP_PORT",
        "not an assignment",
        'OTHER="private',
        "OTHER='private\nOTHOR_APP_PORT=9100\nend'",
        'OTHER="private" trailing',
        "OTHER=private\\",
    ],
)
def test_env_structure_errors_do_not_partially_check_ports_or_expose_values(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    checked_ports: list[int],
    capsys: pytest.CaptureFixture[str],
    bad_line: str,
) -> None:
    Path(".env").write_text(f"OTHOR_APP_PORT=9000\n{bad_line}\n")
    monkeypatch.setenv("OTHOR_APP_PORT", "9200")
    assert doctor.main() == 1
    output = capsys.readouterr().out
    assert ".env line 2:" in output
    assert "single-line literal assignments" in output
    assert "private" not in output
    assert "✓ Docker" in output and "✓ uv" in output and "✓ make" in output
    assert output.endswith("1 problem found.\n")
    assert checked_ports == []


@pytest.mark.parametrize(
    "error",
    [
        PermissionError("private"),
        IsADirectoryError("private"),
        OSError("private"),
        UnicodeDecodeError("utf8", b"\xff", 0, 1, "private"),
    ],
)
def test_env_read_failure_is_actionable_and_private(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    checked_ports: list[int],
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    def fail_read(*args: object, **kwargs: object) -> str:
        raise error

    monkeypatch.setattr(Path, "read_text", fail_read)
    assert doctor.main() == 1
    output = capsys.readouterr().out
    assert "Cannot read .env" in output and "readable UTF-8 file" in output
    assert "private" not in output
    assert checked_ports == []


def test_env_reads_once_per_invocation_from_current_directory(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, checked_ports: list[int], tmp_path: Path
) -> None:
    original_read = Path.read_text
    reads: list[Path] = []

    def read(path: Path, *args: object, **kwargs: object) -> str:
        reads.append(path.resolve())
        return original_read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read)
    _doctor()  # Importing the script must not read .env.
    assert reads == []
    Path(".env").write_text("OTHOR_APP_PORT=9000\n")
    assert doctor.main() == 0
    nested = tmp_path / "other"
    nested.mkdir()
    monkeypatch.chdir(nested)
    Path(".env").write_text("OTHOR_APP_PORT=9100\n")
    assert doctor.main() == 0
    assert reads == [tmp_path / ".env", nested / ".env"]
    assert checked_ports == [9000, *DEFAULT_PORTS[1:], 9100, *DEFAULT_PORTS[1:]]


@pytest.mark.parametrize(
    ("port", "free_spare"),
    [(9000, 9081), (65455, 65535), (65535, None), (65455, None), (9000, None)],
)
def test_env_occupied_port_never_probes_or_suggests_out_of_range_spares(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    port: int,
    free_spare: int | None,
) -> None:
    Path(".env").write_text(f"OTHOR_APP_PORT={port}\n")
    checked: list[int] = []

    def port_free(candidate: int) -> bool:
        assert 1 <= candidate <= 65535
        checked.append(candidate)
        return candidate in DEFAULT_PORTS[1:] or candidate == free_spare

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert doctor.main() == 1
    output = capsys.readouterr().out
    assert checked[0] == port
    assert 8000 not in checked
    if free_spare is None:
        assert "no free spare found" in output
        assert "another unused port from 1 to 65535" in output
        assert "OTHOR_APP_PORT=" not in output
    else:
        assert f"OTHOR_APP_PORT={free_spare} make demo" in output
    assert "make down" in output


@pytest.mark.parametrize(
    ("contents", "shell", "occupied", "variable", "spare"),
    [
        ("OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9080\n", {}, 9000, "OTHOR_APP_PORT", 9081),
        ("OTHOR_APP_PORT=9000\n", {"OTHOR_MAILPIT_PORT": "9080"}, 9000, "OTHOR_APP_PORT", 9081),
        ("OTHOR_APP_PORT=7946\n", {}, 7946, "OTHOR_APP_PORT", 8027),
        ("OTHOR_APP_PORT=9080\nOTHOR_MAILPIT_PORT=9000\n", {}, 9000, "OTHOR_MAILPIT_PORT", 9081),
    ],
)
def test_spare_excludes_all_effective_service_ports(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    contents: str,
    shell: dict[str, str],
    occupied: int,
    variable: str,
    spare: int,
) -> None:
    Path(".env").write_text(contents)
    for key, value in shell.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(doctor, "port_free", lambda port: port != occupied)
    assert doctor.main() == 1
    output = capsys.readouterr().out
    assert f"{variable}={spare} make demo" in output
    assert f"{variable}={occupied + 80} make demo" not in output


def test_reserved_only_spare_at_upper_boundary_uses_manual_remedy(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    Path(".env").write_text("OTHOR_APP_PORT=65455\nOTHOR_MAILPIT_PORT=65535\n")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 65455)
    assert doctor.main() == 1
    output = capsys.readouterr().out
    assert "no free spare found" in output
    assert "OTHOR_APP_PORT=65535" not in output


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
