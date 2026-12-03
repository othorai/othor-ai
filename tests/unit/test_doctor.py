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
    monkeypatch.chdir(tmp_path)
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    for var in ("COMPOSE_FILE", "COMPOSE_ENV_FILES", "COMPOSE_DISABLE_ENV_FILE", "WSL_INTEROP"):
        monkeypatch.delenv(var, raising=False)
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
    assert [line.split()[2] for line in out if line.startswith("✓ Port")] == [
        "8000",
        "8026",
        "1026",
        "5442",
        "5443",
        "3307",
    ]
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


@pytest.mark.parametrize(
    ("contents", "shell_port", "occupied", "spare"),
    [
        ("OTHOR_APP_PORT=8000\nOTHOR_MAILPIT_PORT=8080\n", "", 8000, 8081),
        ("OTHOR_APP_PORT=7946\nOTHOR_ERP_DB_PORT=8028\n", "8027", 7946, 8029),
    ],
    ids=["mailpit-override", "shell-file-and-default"],
)
def test_spare_port_skips_later_configured_ports(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    contents: str,
    shell_port: str,
    occupied: int,
    spare: int,
) -> None:
    (tmp_path / ".env").write_text(contents)
    if shell_port:
        monkeypatch.setenv("OTHOR_SMTP_PORT", shell_port)
    monkeypatch.setattr(doctor, "port_free", lambda port: port != occupied)

    out = lines(doctor)
    index = out.index(f"✗ Port {occupied} (OTHOR_APP_PORT) is taken. Free it, or run:")
    assert out[index + 1] == f"    OTHOR_APP_PORT={spare} make demo"
    assert doctor.main() == 1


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


def test_dotenv_overrides_are_honoured(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text(
        "OTHOR_APP_PORT=9000\n"
        "OTHOR_MAILPIT_PORT=9026\n"
        "OTHOR_SMTP_PORT=9025\n"
        "OTHOR_META_DB_PORT=9542\n"
        "OTHOR_SALES_DW_PORT=9543\n"
        "OTHOR_ERP_DB_PORT=9307\n"
    )
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert doctor.main() == 0
    assert checked == [9000, 9026, 9025, 9542, 9543, 9307]


@pytest.mark.parametrize(
    ("shell_value", "expected"),
    [
        (None, "✓ Port 9000 (OTHOR_APP_PORT) free for the app"),
        ("9100", "✓ Port 9100 (OTHOR_APP_PORT) free for the app"),
        ("", "✓ Port 8000 free for the app"),
    ],
)
def test_port_source_precedence(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shell_value: str | None,
    expected: str,
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9000\n")
    if shell_value is not None:
        monkeypatch.setenv("OTHOR_APP_PORT", shell_value)
    assert expected in lines(doctor)
    assert doctor.main() == 0


@pytest.mark.parametrize("value", ["", "   ", "''", '""'])
def test_empty_dotenv_value_uses_default(doctor: ModuleType, tmp_path: Path, value: str) -> None:
    (tmp_path / ".env").write_text(f"OTHOR_APP_PORT=9000\nOTHOR_APP_PORT={value}\n")
    assert "✓ Port 8000 free for the app" in lines(doctor)
    assert doctor.main() == 0


def test_dotenv_literals_and_comments(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "# OTHOR_APP_PORT=7777\n"
        "\n"
        "   OTHOR_APP_PORT = 9000 # first assignment\n"
        "   export OTHOR_APP_PORT : '9100' # last assignment\n"
        "OTHOR_APP_PORT\n"
        'OTHOR_MAILPIT_PORT="9126"# quoted comment\n'
        "OTHOR_SMTP_PORT=  9125  # unquoted comment\n"
        "OTHOR_META_DB_PORT=+0009542\n",
        encoding="utf-8-sig",
        newline="\r\n",
    )
    out = lines(doctor)
    assert "✓ Port 9100 (OTHOR_APP_PORT) free for the app" in out
    assert "✓ Port 9126 (OTHOR_MAILPIT_PORT) free for the test mailbox" in out
    assert "✓ Port 9125 (OTHOR_SMTP_PORT) free for the test mailbox's SMTP" in out
    assert "✓ Port 9542 (OTHOR_META_DB_PORT) free for the metadata Postgres" in out
    assert doctor.main() == 0


def test_unrelated_entries_are_ignored(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "OTHER='begin\\'ning\n"
        "OTHOR_APP_PORT=7777\n"
        "end'\n"
        'ANOTHER="begin\\"ning\n'
        "OTHOR_ERP_DB_PORT=7777\n"
        'end"\n'
        "UNRELATED=${SOME_OTHER_SETTING:-ignored}\n"
        "COMMAND=$(touch executed)\n"
        "OTHOR_SMTP_PORT=9125\n"
    )
    out = lines(doctor)
    assert "✓ Port 8000 free for the app" in out
    assert "✓ Port 3307 free for the sample MySQL" in out
    assert "✓ Port 9125 (OTHOR_SMTP_PORT) free for the test mailbox's SMTP" in out
    assert not (tmp_path / "executed").exists()
    assert doctor.main() == 0


@pytest.mark.parametrize(
    "value",
    ["private-text", "-1", "0", "65536", "9" * 5000, "²", "18080#literal", '" 18080 "'],
    ids=["text", "negative", "zero", "range", "very-long", "unicode", "hash", "quoted-spaces"],
)
def test_invalid_dotenv_ports_fail_without_showing_the_value(
    doctor: ModuleType, tmp_path: Path, value: str
) -> None:
    (tmp_path / ".env").write_text(f"OTHOR_APP_PORT={value}\n")
    out = lines(doctor)
    index = out.index("✗ OTHOR_APP_PORT isn't a port number.")
    assert (
        out[index + 1] == "    Set OTHOR_APP_PORT to a literal port number from 1 to 65535 in .env."
    )
    assert all("private-text" not in line for line in out)
    assert doctor.main() == 1


@pytest.mark.parametrize("shell_value", [" ", " 9000 "])
def test_nonempty_shell_value_is_used_without_trimming(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shell_value: str
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=9000\n")
    monkeypatch.setenv("OTHOR_APP_PORT", shell_value)
    assert "✗ OTHOR_APP_PORT isn't a port number." in lines(doctor)
    assert doctor.main() == 1


@pytest.mark.parametrize("value", ["${OTHER}", '"$OTHER"', r'"18080\t"'])
def test_unsupported_expansion_is_reported_if_effective(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    (tmp_path / ".env").write_text(f"OTHER=9100\nOTHOR_APP_PORT={value}\n")
    assert "✗ OTHOR_APP_PORT in .env uses interpolation or escapes." in lines(doctor)
    assert doctor.main() == 1
    monkeypatch.setenv("OTHOR_APP_PORT", "9000")
    assert "✓ Port 9000 (OTHOR_APP_PORT) free for the app" in lines(doctor)
    assert doctor.main() == 0


def test_duplicate_ports_across_shell_dotenv_and_default(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", "5442")
    (tmp_path / ".env").write_text("OTHOR_MAILPIT_PORT=5442\n")
    out = lines(doctor)
    assert "✓ Port 5442 (OTHOR_APP_PORT) free for the app" in out
    assert "✗ Port 5442 (OTHOR_MAILPIT_PORT) is set twice." in out
    assert "✗ Port 5442 is set twice." in out
    assert out[-1] == "2 problems found."
    assert doctor.main() == 1


def test_high_occupied_dotenv_port_suggests_a_valid_alternative(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("OTHOR_APP_PORT=65535\n")

    def port_free(port: int) -> bool:
        assert 1 <= port <= 65535
        return port != 65535

    monkeypatch.setattr(doctor, "port_free", port_free)
    out = lines(doctor)
    index = out.index("✗ Port 65535 (OTHOR_APP_PORT) is taken. Free it, or run:")
    fix = out[index + 1].removeprefix("    OTHOR_APP_PORT=").removesuffix(" make demo")
    assert 1 <= int(fix) < 65535
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


@pytest.mark.parametrize("contents", [None, b"\xff"], ids=["directory", "non-utf8"])
def test_dotenv_read_failure(
    doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contents: bytes | None
) -> None:
    dotenv = tmp_path / ".env"
    if contents is None:
        dotenv.mkdir()
    else:
        dotenv.write_bytes(contents)

    def unexpected_port_check(port: int) -> bool:
        pytest.fail(f"Port {port} was checked without knowing the configuration")

    monkeypatch.setattr(doctor, "port_free", unexpected_port_check)
    assert "✗ Cannot read .env." in lines(doctor)
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ('OTHOR_APP_PORT="private-text', "has an unterminated quoted value"),
        ('OTHOR_APP_PORT="9000" private-text', "has unexpected text after a quoted value"),
        ("OTHOR_APP_PORT private-text=9000", "has an invalid variable assignment"),
    ],
)
def test_malformed_dotenv_reports_the_line_without_showing_its_value(
    doctor: ModuleType, tmp_path: Path, entry: str, message: str
) -> None:
    (tmp_path / ".env").write_text(f"# comment\n{entry}\n")
    out = lines(doctor)
    assert f"✗ .env line 2 {message}." in out
    assert all("private-text" not in line for line in out)
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("variable", "value", "in_shell"),
    [
        ("COMPOSE_ENV_FILES", "alternate.env", True),
        ("COMPOSE_DISABLE_ENV_FILE", "true", True),
        ("COMPOSE_FILE", "../compose.yml", False),
    ],
)
def test_custom_compose_selection_fails_clearly(
    doctor: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    value: str,
    in_shell: bool,
) -> None:
    if in_shell:
        monkeypatch.setenv(variable, value)
    else:
        (tmp_path / ".env").write_text(f"{variable}={value}\n")
    out = lines(doctor)
    assert "✗ Custom Compose file or .env selection is unsupported by make doctor." in out
    assert not any(line.startswith("✓ Port") for line in out)
    assert doctor.main() == 1


@pytest.mark.parametrize(
    "filename",
    [
        "compose.yaml",
        "compose.yml",
        "compose.override.yaml",
        "compose.override.yml",
        "docker-compose.override.yaml",
        "docker-compose.override.yml",
    ],
)
def test_automatically_discovered_compose_file_is_reported(
    doctor: ModuleType, tmp_path: Path, filename: str
) -> None:
    (tmp_path / filename).touch()
    out = lines(doctor)
    assert f"✗ Compose automatically discovers {filename}." in out
    assert not any(line.startswith("✓ Port") for line in out)
    assert doctor.main() == 1


def test_explicit_bundled_compose_file_disables_discovery(
    doctor: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / "compose.yaml").touch()
    (tmp_path / "docker-compose.override.yml").touch()
    (tmp_path / ".env").write_text("COMPOSE_FILE=./docker-compose.yml\nOTHOR_APP_PORT=9000\n")
    assert "✓ Port 9000 (OTHOR_APP_PORT) free for the app" in lines(doctor)
    assert doctor.main() == 0


def test_lower_priority_legacy_compose_file_is_ignored(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / "docker-compose.yml").touch()
    (tmp_path / "docker-compose.yaml").touch()
    assert doctor.main() == 0


def test_each_invocation_reads_current_dotenv_without_exporting_values(
    doctor: ModuleType, tmp_path: Path
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("OTHOR_APP_PORT=9000\n")
    assert "✓ Port 9000 (OTHOR_APP_PORT) free for the app" in lines(doctor)
    assert "OTHOR_APP_PORT" not in doctor.os.environ
    dotenv.write_text("OTHOR_APP_PORT=9100\n")
    assert "✓ Port 9100 (OTHOR_APP_PORT) free for the app" in lines(doctor)
    dotenv.unlink()
    assert "✓ Port 8000 free for the app" in lines(doctor)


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
