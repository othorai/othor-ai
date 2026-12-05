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
    ("value", "problem"),
    [
        ("abc", "isn't a port number"),
        ("0", "isn't a port number"),
        ("65536", "isn't a port number"),
        ("-1", "isn't a port number"),
        ("²", "isn't a port number"),
        ("٠", "isn't a port number"),
        (" 9011 ", "isn't a port number"),
        (" ", "isn't a port number"),
        ("8026", "is set twice"),
    ],
)
def test_bad_overrides(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str, problem: str
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", value)
    out_lines = lines(doctor)
    out = "\n".join(out_lines)
    assert problem in out
    assert "in .env" not in out
    if problem == "isn't a port number":
        assert f"✗ OTHOR_APP_PORT={value!r} isn't a port number." in out_lines
        assert "    export OTHOR_APP_PORT=<1-65535>" in out_lines
    assert doctor.main() == 1


def test_parse_dotenv_handles_syntax_and_edge_cases() -> None:
    mod = _doctor()
    before_env = dict(os.environ)
    text = (
        "\ufeff"
        + "\r\n".join(
            [
                "",
                "   # full-line comment",
                "MALFORMED_LINE_WITHOUT_EQUALS",
                "OTHOR_APP_PORT",
                "export",
                "export # COMMENTED_EXPORT=9999",
                "BAD KEY=9999",
                "=missing_key",
                "   =blank_key",
                "PLAIN = 9001",
                "  INDENTED = 9002  ",
                "export EXPORTED=9003",
                "export   SPACED_EXPORT = 9004",
                "export_name_kept=ok",
                "WITH_EQUALS=postgres://user:p=w@host/db",
                "EMPTY_PLAIN=",
                "EMPTY_SPACES=   ",
                "EMPTY_COMMENT=   # trailing comment",
                'EMPTY_DQ=""',
                "EMPTY_SQ=''",
                'DOUBLE_QUOTED="value with spaces"',
                "SINGLE_QUOTED='single value'",
                'HASH_INSIDE_DQ="abc#123" # trailing comment',
                "HASH_INSIDE_SQ='xyz#789' # trailing comment",
                'ESCAPED_DQ="a\\"b"',
                "UNQUOTED_COMMENT=8088   # inline comment",
                "UNQUOTED_NO_SPACE_HASH=foo#bar",
                "HASH_PREFIX_PORT=#9011",
                "DUP=first",
                "DUP=second",
                "CLEARED=9100",
                "CLEARED=",
            ]
        )
        + "\r\n"
    )
    parsed = mod.parse_dotenv(text)
    assert parsed == {
        "PLAIN": "9001",
        "INDENTED": "9002",
        "EXPORTED": "9003",
        "SPACED_EXPORT": "9004",
        "export_name_kept": "ok",
        "WITH_EQUALS": "postgres://user:p=w@host/db",
        "EMPTY_PLAIN": "",
        "EMPTY_SPACES": "",
        "EMPTY_COMMENT": "# trailing comment",
        "EMPTY_DQ": "",
        "EMPTY_SQ": "",
        "DOUBLE_QUOTED": "value with spaces",
        "SINGLE_QUOTED": "single value",
        "HASH_INSIDE_DQ": "abc#123",
        "HASH_INSIDE_SQ": "xyz#789",
        "ESCAPED_DQ": 'a"b',
        "UNQUOTED_COMMENT": "8088",
        "UNQUOTED_NO_SPACE_HASH": "foo#bar",
        "HASH_PREFIX_PORT": "#9011",
        "DUP": "second",
        "CLEARED": "",
    }
    assert "OTHOR_APP_PORT" not in parsed
    assert dict(os.environ) == before_env


def test_load_dotenv_missing_file_returns_empty(tmp_path: Path) -> None:
    mod = _doctor()
    assert mod.load_dotenv(tmp_path / "does-not-exist.env") == {}


def test_load_dotenv_handles_utf8_bom_and_crlf(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_bytes(
        b"\xef\xbb\xbf# CRLF + UTF-8 BOM\r\nOTHOR_APP_PORT=9102\r\nOTHOR_ERP_DB_PORT=3312\r\n"
    )
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert doctor.load_dotenv(doctor.ENV_FILE) == {
        "OTHOR_APP_PORT": "9102",
        "OTHOR_ERP_DB_PORT": "3312",
    }
    assert doctor.main() == 0
    assert checked == [9102, 8026, 1026, 5442, 5443, 3312]


def test_unreadable_or_corrupt_dotenv_is_treated_as_absent(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bad_utf8 = tmp_path / "bad_utf8.env"
    bad_utf8.write_bytes(b"\xff\xfe\x00\x00")
    assert doctor.load_dotenv(bad_utf8) == {}

    env_dir = tmp_path / "env_dir"
    env_dir.mkdir()
    assert doctor.load_dotenv(env_dir) == {}

    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9100\n", encoding="utf-8")

    def deny_read(self: Path, *args: object, **kwargs: object) -> str:
        raise PermissionError("permission denied")

    monkeypatch.setattr(Path, "read_text", deny_read)
    assert doctor.load_dotenv() == {}
    assert doctor.main() == 0


def test_dotenv_only_values_and_precedence_with_env(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text(
        "\n".join(
            [
                "# custom ports",
                "OTHOR_META_DB_PORT",
                'OTHOR_APP_PORT="9100" # app override',
                "export OTHOR_MAILPIT_PORT='8126'",
                "OTHOR_ERP_DB_PORT=3310",
                "OTHOR_SALES_DW_PORT=5543",
                "OTHOR_SALES_DW_PORT=",
                "OTHOR_SMTP_PORT=",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("OTHOR_ERP_DB_PORT", "3399")
    monkeypatch.setenv("OTHOR_MAILPIT_PORT", "")
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    out = lines(doctor)
    # OTHOR_APP_PORT from .env (9100), OTHOR_MAILPIT_PORT empty in env overrides .env -> default
    # 8026, OTHOR_SMTP_PORT empty in env/.env -> default 1026, OTHOR_META_DB_PORT without '=' is
    # unset -> default 5442, OTHOR_SALES_DW_PORT cleared to empty by duplicate key -> default 5443,
    # OTHOR_ERP_DB_PORT overridden by env (3399).
    assert checked == [9100, 8026, 1026, 5442, 5443, 3399]
    assert "✓ Port 9100 (OTHOR_APP_PORT) free for the app" in out
    assert "✓ Port 8026 free for the test mailbox" in out
    assert "✓ Port 5442 free for the metadata Postgres" in out
    assert "✓ Port 3399 (OTHOR_ERP_DB_PORT) free for the sample MySQL" in out
    assert "OTHOR_APP_PORT" not in os.environ


def test_dotenv_resolves_relative_to_script_not_cwd(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert _doctor().ENV_FILE == ROOT / ".env"

    repo_env = tmp_path / "repo" / ".env"
    repo_env.parent.mkdir()
    repo_env.write_text("OTHOR_APP_PORT=9123\n", encoding="utf-8")

    caller_cwd = tmp_path / "caller"
    caller_cwd.mkdir()
    (caller_cwd / ".env").write_text("OTHOR_APP_PORT=7777\n", encoding="utf-8")

    monkeypatch.setattr(doctor, "ENV_FILE", repo_env)
    monkeypatch.chdir(caller_cwd)
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert doctor.main() == 0
    assert checked[0] == 9123


@pytest.mark.parametrize(
    "raw",
    [
        "²",
        "٠",
        "0",
        "65536",
        "-1",
        "+8000",
        "80_00",
        "not-a-port",
        "9000#comment",
        '"9000" extra',
        "'9000' extra",
        '"9000',
        "9000 9001",
    ],
)
def test_invalid_or_malformed_port_in_dotenv_reports_source_without_crashing(
    doctor: ModuleType, raw: str
) -> None:
    doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={raw}\n", encoding="utf-8")
    out_lines = lines(doctor)
    out = "\n".join(out_lines)
    assert f"✗ OTHOR_APP_PORT={raw!r} in .env isn't a port number." in out_lines
    assert "    Set OTHOR_APP_PORT=<1-65535> in .env (or export OTHOR_APP_PORT=<1-65535>)." in out
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('" 9011 "', " 9011 "),
        ("' 9011 '", " 9011 "),
        ('" "', " "),
        ("' '", " "),
    ],
)
def test_quoted_whitespace_port_in_dotenv_is_rejected_like_compose(
    doctor: ModuleType, raw: str, expected: str
) -> None:
    doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={raw}\n", encoding="utf-8")
    out_lines = lines(doctor)
    assert f"✗ OTHOR_APP_PORT={expected!r} in .env isn't a port number." in out_lines
    assert (
        "    Set OTHOR_APP_PORT=<1-65535> in .env (or export OTHOR_APP_PORT=<1-65535>)."
        in out_lines
    )
    assert doctor.main() == 1


def test_unquoted_outer_whitespace_port_in_dotenv_is_accepted_like_compose(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT= 9011 \n", encoding="utf-8")
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert doctor.main() == 0
    out_lines = capsys.readouterr().out.splitlines()
    assert checked == [9011, 8026, 1026, 5442, 5443, 3307]
    assert "✓ Port 9011 (OTHOR_APP_PORT) free for the app" in out_lines


def test_unquoted_inline_space_comment_accepted_and_tab_comment_rejected(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)

    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9011 # comment\n", encoding="utf-8")
    assert doctor.main() == 0
    ok_lines = capsys.readouterr().out.splitlines()
    assert checked == [9011, 8026, 1026, 5442, 5443, 3307]
    assert "✓ Port 9011 (OTHOR_APP_PORT) free for the app" in ok_lines

    checked.clear()
    bad = "9011\t# comment"
    doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={bad}\n", encoding="utf-8")
    assert doctor.main() == 1
    err_lines = capsys.readouterr().out.splitlines()
    assert f"✗ OTHOR_APP_PORT={bad!r} in .env isn't a port number." in err_lines
    assert (
        "    Set OTHOR_APP_PORT=<1-65535> in .env (or export OTHOR_APP_PORT=<1-65535>)."
        in err_lines
    )
    assert checked == [8026, 1026, 5442, 5443, 3307]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("#9011", "#9011"),
        (" # c", "# c"),
    ],
)
def test_hash_prefixed_value_in_dotenv_is_rejected_like_compose(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    raw: str,
    expected: str,
) -> None:
    doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={raw}\n", encoding="utf-8")
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert doctor.main() == 1
    out_lines = capsys.readouterr().out.splitlines()
    assert f"✗ OTHOR_APP_PORT={expected!r} in .env isn't a port number." in out_lines
    assert (
        "    Set OTHOR_APP_PORT=<1-65535> in .env (or export OTHOR_APP_PORT=<1-65535>)."
        in out_lines
    )
    assert checked == [8026, 1026, 5442, 5443, 3307]


@pytest.mark.parametrize(
    ("dotenv_text", "expected"),
    [
        ("OTHOR_APP_PORT=${VAR}\n", "${VAR}"),
        ("OTHOR_APP_PORT=${VAR:-9011}\n", "${VAR:-9011}"),
        ('OTHOR_APP_PORT="${VAR:-9011}"\n', "${VAR:-9011}"),
        ("OTHOR_APP_PORT=$VAR\n", "$VAR"),
        ("VAR=9016\nOTHOR_APP_PORT=${VAR}\n", "${VAR}"),
    ],
)
def test_compose_interpolation_in_dotenv_reports_explicit_diagnostic(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, dotenv_text: str, expected: str
) -> None:
    monkeypatch.setenv("VAR", "9016")
    doctor.ENV_FILE.write_text(dotenv_text, encoding="utf-8")
    out_lines = lines(doctor)
    assert (
        f"✗ OTHOR_APP_PORT={expected!r} in .env uses Compose interpolation,"
        " which doctor does not resolve." in out_lines
    )
    assert (
        "    Run `docker compose config` to inspect the resolved port,"
        " or set OTHOR_APP_PORT=<1-65535> in .env." in out_lines
    )
    assert doctor.main() == 1


def test_load_dotenv_reads_final_line_without_trailing_newline(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9019", encoding="utf-8")
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(doctor, "port_free", port_free)
    assert doctor.load_dotenv(doctor.ENV_FILE) == {"OTHOR_APP_PORT": "9019"}
    assert doctor.main() == 0
    assert checked == [9019, 8026, 1026, 5442, 5443, 3307]


@pytest.mark.parametrize(
    ("dotenv_text", "env_overrides", "expected_line"),
    [
        (
            "OTHOR_APP_PORT=9000\n",
            {"OTHOR_MAILPIT_PORT": "9000"},
            "✗ Port 9000 (OTHOR_MAILPIT_PORT) is set twice.",
        ),
        (
            "OTHOR_APP_PORT=8026\n",
            {},
            "✗ Port 8026 is set twice.",
        ),
    ],
)
def test_duplicate_ports_across_dotenv_and_env(
    doctor: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    dotenv_text: str,
    env_overrides: dict[str, str],
    expected_line: str,
) -> None:
    doctor.ENV_FILE.write_text(dotenv_text, encoding="utf-8")
    for k, v in env_overrides.items():
        monkeypatch.setenv(k, v)
    out = lines(doctor)
    assert expected_line in out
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
