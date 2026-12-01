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
    mod = _doctor()
    for var, _, _ in mod.PORTS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.delenv("WSL_INTEROP", raising=False)
    monkeypatch.setattr(mod, "OS", "darwin")
    monkeypatch.setattr(mod, "wsl_kind", lambda: "")
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env")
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


def test_default_env_file_resolves_to_repo_root() -> None:
    mod = _doctor()
    assert mod.ENV_FILE == ROOT / ".env"


def test_missing_or_empty_dotenv_preserves_defaults(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda port: checked.append(port) or True)

    assert not doctor.ENV_FILE.exists()
    assert doctor.main() == 0
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]

    checked.clear()
    doctor.ENV_FILE.write_text("\n   # only comments\n\n", encoding="utf-8")
    assert doctor.main() == 0
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]


@pytest.mark.parametrize(
    ("var", "port", "index"),
    [
        ("OTHOR_APP_PORT", 18000, 0),
        ("OTHOR_MAILPIT_PORT", 18026, 1),
        ("OTHOR_SMTP_PORT", 11026, 2),
        ("OTHOR_META_DB_PORT", 15442, 3),
        ("OTHOR_SALES_DW_PORT", 15443, 4),
        ("OTHOR_ERP_DB_PORT", 13307, 5),
    ],
)
def test_dotenv_supports_each_port_variable(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    var: str,
    port: int,
    index: int,
) -> None:
    doctor.ENV_FILE.write_text(f"{var}={port}\n", encoding="utf-8")
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    assert doctor.main() == 0
    assert checked[index] == port
    assert var not in os.environ
    assert f"✓ Port {port} ({var}) free" in "\n".join(lines(doctor))


def test_dotenv_all_six_ports_configured_together(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text(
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
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    assert doctor.main() == 0
    assert checked == [18000, 18026, 11026, 15442, 15443, 13307]


def test_process_env_takes_precedence_over_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\nOTHOR_ERP_DB_PORT=3310\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "9100")
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    out = lines(doctor)
    assert checked == [9100, 8026, 1026, 5442, 5443, 3310]
    assert "✓ Port 9100 (OTHOR_APP_PORT) free for the app" in out
    assert "✓ Port 3310 (OTHOR_ERP_DB_PORT) free for the sample MySQL" in out
    assert doctor.main() == 0


@pytest.mark.parametrize("env_value", ["", "   "])
def test_empty_process_env_follows_compose_default_over_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, env_value: str
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", env_value)
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    out = lines(doctor)
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]
    assert "✓ Port 8000 free for the app" in out
    assert doctor.main() == 0


@pytest.mark.parametrize("bad_value", ["abc", "0", "-1", "65536", "99999", "²"])
def test_invalid_process_env_does_not_fall_back_to_dotenv(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, bad_value: str
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", bad_value)
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    out = "\n".join(lines(doctor))
    assert "isn't a port number" in out
    assert 9000 not in checked
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("dotenv_line", "expected"),
    [
        ("OTHOR_APP_PORT=abc", "isn't a port number"),
        ("OTHOR_APP_PORT=0", "isn't a port number"),
        ("OTHOR_APP_PORT=-5", "isn't a port number"),
        ("OTHOR_APP_PORT=65536", "isn't a port number"),
        ("OTHOR_APP_PORT=99999", "isn't a port number"),
        ("OTHOR_APP_PORT=9000#comment", "isn't a port number"),
        ("OTHOR_APP_PORT= #comment", "isn't a port number"),
        ("OTHOR_APP_PORT=#comment", "isn't a port number"),
        ("OTHOR_APP_PORT=9000 9001", "isn't a port number"),
        ("OTHOR_APP_PORT=²", "isn't a port number"),
        ("OTHOR_APP_PORT=${BASE_PORT}", "isn't a port number"),
        ("OTHOR_APP_PORT=$BASE_PORT", "isn't a port number"),
        ('OTHOR_APP_PORT="9000', "unterminated double-quoted value"),
        ("OTHOR_APP_PORT='9000", "unterminated single-quoted value"),
        ('OTHOR_APP_PORT="9000" extra', "unexpected text after the closing quote"),
        ("OTHOR_APP_PORT='9000' extra", "unexpected text after the closing quote"),
    ],
)
def test_invalid_dotenv_values_produce_actionable_errors(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    dotenv_line: str,
    expected: str,
) -> None:
    doctor.ENV_FILE.write_text(f"{dotenv_line}\n", encoding="utf-8")
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    out = "\n".join(lines(doctor))
    assert expected in out
    assert 8000 not in checked
    assert doctor.main() == 1


def test_dotenv_quotes_whitespace_comments_export_and_repeats(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = (
        "\ufeff"
        "# leading comment\r\n"
        "\r\n"
        "  OTHOR_APP_PORT = '9001'   # single quoted with inline comment\r\n"
        'export OTHOR_MAILPIT_PORT="9002" # double quoted with export\r\n'
        "  export\tOTHOR_SMTP_PORT=9003 # unquoted inline comment\r\n"
        'OTHOR_META_DB_PORT=" 9004 "\r\n'
        "OTHOR_SALES_DW_PORT=9005\r\n"
        "OTHOR_SALES_DW_PORT=9006\r\n"
        "OTHOR_ERP_DB_PORT=9007\r\n"
        "OTHOR_ERP_DB_PORT=\r\n"
    )
    doctor.ENV_FILE.write_text(content, encoding="utf-8")
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    assert doctor.main() == 0
    assert checked == [9001, 9002, 9003, 9004, 9006, 3307]


def test_dotenv_empty_quoted_value_falls_back_to_default(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=\"\"\nOTHOR_SMTP_PORT=''\n", encoding="utf-8")
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    assert doctor.main() == 0
    assert checked == [8000, 8026, 1026, 5442, 5443, 3307]


def test_dotenv_unrelated_variables_do_not_affect_checks(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text(
        "\n".join(
            [
                "OTHOR_SECRET_KEY='unterminated-is-ignored-for-unrelated-key",
                "OTHER_PORT=${OTHOR_APP_PORT:-8000}",
                "export_port=99999",
                "OTHOR_APP_PORT=9010",
            ]
        ),
        encoding="utf-8",
    )
    checked: list[int] = []
    monkeypatch.setattr(doctor, "port_free", lambda p: checked.append(p) or True)

    assert doctor.main() == 0
    assert checked == [9010, 8026, 1026, 5442, 5443, 3307]


@pytest.mark.parametrize(
    ("env_overrides", "dotenv_text"),
    [
        ({}, "OTHOR_APP_PORT=8026\n"),
        ({}, "OTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=9000\n"),
        ({"OTHOR_APP_PORT": "9000"}, "OTHOR_MAILPIT_PORT=9000\n"),
    ],
)
def test_duplicate_ports_detected_across_env_and_dotenv(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    env_overrides: dict[str, str],
    dotenv_text: str,
) -> None:
    doctor.ENV_FILE.write_text(dotenv_text, encoding="utf-8")
    for key, value in env_overrides.items():
        monkeypatch.setenv(key, value)

    out = "\n".join(lines(doctor))
    assert "is set twice" in out
    assert doctor.main() == 1


def test_occupied_dotenv_port_reports_actionable_failure(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    taken = {9000, 9080}
    monkeypatch.setattr(doctor, "port_free", lambda port: port not in taken)

    out = lines(doctor)
    i = out.index("✗ Port 9000 (OTHOR_APP_PORT) is taken. Free it, or run:")
    assert out[i + 1] == "    OTHOR_APP_PORT=9081 make demo"
    assert out[-2] == "If Othor AI is already running, `make down` stops it and frees its ports."
    assert doctor.main() == 1


def test_taken_port_near_65535_suggests_valid_port(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=65500\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 65500)

    out = "\n".join(lines(doctor))
    assert "✗ Port 65500 (OTHOR_APP_PORT) is taken. Free it, or run:" in out
    assert "OTHOR_APP_PORT=65320 make demo" in out
    assert doctor.main() == 1


def test_dotenv_is_read_once_per_checks_call(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    calls = 0
    real_load = doctor.load_dotenv

    def counting_load(path: Path, keys: object) -> object:
        nonlocal calls
        calls += 1
        return real_load(path, keys)

    monkeypatch.setattr(doctor, "load_dotenv", counting_load)
    assert doctor.main() == 0
    assert calls == 1


def test_unreadable_dotenv_reports_actionable_error(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_bytes(b"\xff\xfe\x00invalid")
    out = "\n".join(lines(doctor))
    assert "Couldn't read .env" in out
    assert doctor.main() == 1

    doctor.ENV_FILE.unlink()
    doctor.ENV_FILE.mkdir()
    out_dir = "\n".join(lines(doctor))
    assert "Couldn't read .env" in out_dir
    assert doctor.main() == 1

    def deny(*_a: object, **_k: object) -> str:
        raise PermissionError("permission denied")

    doctor.ENV_FILE.rmdir()
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n", encoding="utf-8")
    monkeypatch.setattr(Path, "read_text", deny)
    out_perm = "\n".join(lines(doctor))
    assert "Couldn't read .env" in out_perm
    assert doctor.main() == 1


def test_malformed_dotenv_syntax_errors_even_with_env_override(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text('OTHOR_APP_PORT="9000\n', encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "9100")
    out = "\n".join(lines(doctor))
    assert "unterminated double-quoted value" in out
    assert doctor.main() == 1


def test_valid_dotenv_syntax_with_bad_port_is_overridden_by_env(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=abc\n", encoding="utf-8")
    monkeypatch.setenv("OTHOR_APP_PORT", "9100")
    assert doctor.main() == 0
    assert "✓ Port 9100 (OTHOR_APP_PORT) free for the app" in lines(doctor)


def test_dangling_dotenv_symlink_reports_actionable_error(
    doctor: ModuleType, tmp_path: Path
) -> None:
    doctor.ENV_FILE.symlink_to(tmp_path / "missing.env")
    out = "\n".join(lines(doctor))
    assert "Couldn't read .env" in out
    assert doctor.main() == 1
