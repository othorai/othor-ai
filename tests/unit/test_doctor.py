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
    and no .env in the repo (a developer's real one must not change the tests)."""
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.delenv("WSL_INTEROP", raising=False)
    monkeypatch.setattr(mod, "OS", "darwin")
    monkeypatch.setattr(mod, "wsl_kind", lambda: "")
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / "no.env")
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


@pytest.fixture
def env_file(doctor: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where the doctor looks for .env; tests write to it, or leave it missing."""
    path = tmp_path / ".env"
    monkeypatch.setattr(doctor, "ENV_FILE", path)
    return path


def test_a_dotenv_override_is_honoured(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text("OTHOR_META_DB_PORT=6000\n")
    out = lines(doctor)
    assert "✓ Port 6000 (OTHOR_META_DB_PORT in .env) free for the metadata Postgres" in out


def test_the_environment_beats_dotenv(
    doctor: ModuleType, env_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", "7001")
    env_file.write_text("OTHOR_APP_PORT=9001\n")
    assert "✓ Port 7001 (OTHOR_APP_PORT) free for the app" in lines(doctor)


def test_a_quoted_dotenv_value(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text('OTHOR_APP_PORT="9001"\n')
    assert "✓ Port 9001 (OTHOR_APP_PORT in .env) free for the app" in lines(doctor)


def test_an_inline_comment_after_a_dotenv_value(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text("OTHOR_APP_PORT=9002 # the app\n")
    assert "✓ Port 9002 (OTHOR_APP_PORT in .env) free for the app" in lines(doctor)


def test_an_invalid_dotenv_port(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text("OTHOR_APP_PORT=abc\n")
    out = lines(doctor)
    i = out.index("✗ OTHOR_APP_PORT='abc' in .env isn't a port number.")
    assert out[i + 1] == "    Set OTHOR_APP_PORT=<1-65535> in .env, or delete that line."
    assert doctor.main() == 1


def test_a_missing_dotenv_leaves_the_defaults(doctor: ModuleType, env_file: Path) -> None:
    out = lines(doctor)
    assert "✓ Port 8000 free for the app" in out
    assert sum(line.startswith("✓ Port") for line in out) == 6
    assert doctor.main() == 0


def test_two_dotenv_vars_on_one_port_are_a_duplicate(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text("OTHOR_APP_PORT=6000\nOTHOR_META_DB_PORT=6000\n")
    out = lines(doctor)
    i = out.index("✗ Port 6000 (OTHOR_META_DB_PORT in .env) is set twice.")
    assert out[i + 1] == "    Give OTHOR_META_DB_PORT a port no other variable uses."
    assert doctor.main() == 1


def test_the_repo_s_own_env_example_parses(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text((ROOT / ".env.example").read_text(encoding="utf-8"))
    out = lines(doctor)
    assert not any(line.startswith("✗") for line in out)
    assert doctor.main() == 0


def test_the_env_file_lives_next_to_the_compose_file() -> None:
    # a fresh module: the doctor fixture replaces ENV_FILE with a test path on purpose
    assert _doctor().ENV_FILE == ROOT / ".env"


def test_an_empty_shell_variable_hides_dotenv(
    doctor: ModuleType, env_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `${VAR:-default}`: the shell wins even when empty, so an empty export hides the .env value
    monkeypatch.setenv("OTHOR_APP_PORT", "")
    env_file.write_text("OTHOR_APP_PORT=9001\n")
    assert "✓ Port 8000 free for the app" in lines(doctor)


@pytest.mark.parametrize("value", ["   ", " 9001 "])
def test_shell_whitespace_is_rejected_like_compose(
    doctor: ModuleType, env_file: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", value)
    env_file.write_text("OTHOR_APP_PORT=9001\n")
    out = lines(doctor)
    assert f"✗ OTHOR_APP_PORT={value!r} isn't a port number." in out
    assert doctor.main() == 1


def test_a_bom_at_the_start_of_env_is_ignored(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_bytes(b"\xef\xbb\xbfOTHOR_APP_PORT=9001\n")
    assert "✓ Port 9001 (OTHOR_APP_PORT in .env) free for the app" in lines(doctor)


def test_an_undecodable_env_file_is_one_problem(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_bytes(b"OTHOR_APP_PORT=9001\n\xff\xfe secret bytes")
    out = lines(doctor)
    i = out.index("✗ Couldn't read .env as UTF-8.")
    assert out[i + 1] == "    Save .env with UTF-8 encoding."
    assert "✓ Port 8000 free for the app" in out  # the ports still check, at their defaults
    joined = "\n".join(out)
    assert "secret bytes" not in joined and "OTHOR_APP_PORT" not in joined
    assert doctor.main() == 1


def test_an_unopenable_env_path_is_one_problem(doctor: ModuleType, env_file: Path) -> None:
    env_file.mkdir()  # a directory triggers IsADirectoryError (OSError) everywhere, even as root
    out = lines(doctor)
    i = out.index("✗ Couldn't open .env.")
    assert out[i + 1] == "    Check that .env is a readable file: ls -ld .env"
    assert doctor.main() == 1


@pytest.mark.parametrize("line", ["OTHOR_APP_PORT=${BASE:-9}\n", 'OTHOR_APP_PORT="${BASE:-9}"\n'])
def test_an_interpolated_dotenv_value_is_named(
    doctor: ModuleType, env_file: Path, line: str
) -> None:
    env_file.write_text(line)
    out = lines(doctor)
    i = out.index("✗ OTHOR_APP_PORT='${BASE:-9}' in .env uses $, which make doctor can't work out.")
    assert out[i + 1] == "    Set a plain port number in .env."
    assert doctor.main() == 1


def test_single_quoted_dollar_is_literal_not_interpolated(
    doctor: ModuleType, env_file: Path
) -> None:
    env_file.write_text("OTHOR_APP_PORT='${BASE:-9}'\n")
    out = lines(doctor)
    i = out.index("✗ OTHOR_APP_PORT='${BASE:-9}' in .env isn't a port number.")
    assert out[i + 1] == "    Set OTHOR_APP_PORT=<1-65535> in .env, or delete that line."
    assert doctor.main() == 1


def test_a_superscript_digit_is_not_a_port(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text("OTHOR_APP_PORT=9²\n")
    out = lines(doctor)
    i = out.index("✗ OTHOR_APP_PORT='9²' in .env isn't a port number.")
    assert out[i + 1] == "    Set OTHOR_APP_PORT=<1-65535> in .env, or delete that line."
    assert doctor.main() == 1


def test_a_huge_digit_string_is_rejected_without_crashing(
    doctor: ModuleType, env_file: Path
) -> None:
    env_file.write_text(f"OTHOR_APP_PORT={'9' * 5000}\n")
    out = "\n".join(lines(doctor))
    assert "isn't a port number." in out
    assert doctor.main() == 1


def test_a_hash_without_a_space_stays_in_the_value(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text("OTHOR_APP_PORT=9003#x\n")
    out = lines(doctor)
    assert "✗ OTHOR_APP_PORT='9003#x' in .env isn't a port number." in out


@pytest.mark.parametrize("rhs", ["# mailbox", " # mailbox"])
def test_a_leading_hash_value_is_invalid_as_in_compose(
    doctor: ModuleType, env_file: Path, rhs: str
) -> None:
    env_file.write_text(f"OTHOR_MAILPIT_PORT={rhs}\n")
    out = lines(doctor)
    assert "✗ OTHOR_MAILPIT_PORT='# mailbox' in .env isn't a port number." in out
    assert doctor.main() == 1


def test_quoted_export_duplicate_crlf_and_empty_values(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_bytes(
        b'export OTHOR_APP_PORT="9000"\r\n'
        b"export\tOTHOR_APP_PORT = '9001' # last line wins\r\n"
        b'OTHOR_SMTP_PORT="1027" # the mailbox\r\n'
        b"OTHOR_MAILPIT_PORT=\r\n"
        b"OTHOR_META_DB_PORT=05442\r\n"
        b'OTHOR_SECRET_KEY="multiline-or-secret-ignored\r\n'
    )
    out = lines(doctor)
    assert "✓ Port 9001 (OTHOR_APP_PORT in .env) free for the app" in out
    assert "✓ Port 1027 (OTHOR_SMTP_PORT in .env) free for the test mailbox's SMTP" in out
    assert "✓ Port 8026 free for the test mailbox" in out
    assert "✓ Port 5442 (OTHOR_META_DB_PORT in .env) free for the metadata Postgres" in out
    assert doctor.main() == 0


@pytest.mark.parametrize(
    "content",
    ['OTHOR_APP_PORT="9001\n', "OTHOR_APP_PORT='9001\n", 'OTHOR_APP_PORT="9001\\"\n'],
)
def test_an_unclosed_quote_in_dotenv_names_only_the_line(
    doctor: ModuleType, env_file: Path, content: str
) -> None:
    env_file.write_text(f"# header\n{content}")
    out = lines(doctor)
    i = out.index("✗ Line 2 of .env has an unclosed quote.")
    assert out[i + 1] == "    Close the quote in .env, or remove it."
    assert "9001" not in "\n".join(out)
    assert doctor.main() == 1


def test_dotenv_keeps_only_the_six_port_vars(doctor: ModuleType, env_file: Path) -> None:
    env_file.write_text("OTHOR_SECRET_KEY=super-secret\nOTHOR_APP_PORT=9001\n")
    parsed = doctor.read_dotenv(env_file)
    assert parsed == {"OTHOR_APP_PORT": ("9001", True)}


def test_high_taken_port_suggests_a_valid_spare(
    doctor: ModuleType, env_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file.write_text("OTHOR_APP_PORT=65500\n")
    checked: list[int] = []

    def port_free(port: int) -> bool:
        assert 1 <= port <= 65535
        checked.append(port)
        return port != 65500

    monkeypatch.setattr(doctor, "port_free", port_free)
    out = lines(doctor)
    i = out.index("✗ Port 65500 (OTHOR_APP_PORT in .env) is taken. Free it, or run:")
    assert out[i + 1] == "    OTHOR_APP_PORT=8080 make demo"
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
