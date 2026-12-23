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
    """A machine where everything passes: tools installed, daemon up, macOS, ports free, and
    no `.env` yet (a fresh clone)."""
    mod = _doctor()
    monkeypatch.setattr(mod, "ENV_FILE", tmp_path / ".env")  # never the developer's own
    monkeypatch.setattr(mod, "DATA_DIR", tmp_path / "data")  # none yet, as in a fresh clone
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


def test_daemon_fix_on_linux_works_without_systemd(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#213: not every Linux runs systemd, so the fix names the service command too."""
    monkeypatch.setattr(doctor, "OS", "linux")
    fake_run(monkeypatch, doctor, {**VERSIONS, ("docker", "version"): (1, DOCKER_NO_DAEMON)})
    text = "\n".join(lines(doctor))
    assert "sudo systemctl start docker" in text and "sudo service docker start" in text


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


SOCKET_DENIED = (
    "permission denied while trying to connect to the Docker daemon socket at "
    'unix:///var/run/docker.sock: Get "http://%2Fvar%2Frun%2Fdocker.sock/v1.47/version": '
    "dial unix /var/run/docker.sock: connect: permission denied"
)


def socket_denied(monkeypatch: pytest.MonkeyPatch, mod: ModuleType) -> None:
    """`docker version` as a user outside the docker group: the client prints, the server
    part is missing, and the error is on stderr (othor-ai #222)."""

    def run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str] | None:
        if tuple(cmd) == ("docker", "version"):
            return subprocess.CompletedProcess(list(cmd), 1, DOCKER_NO_DAEMON, SOCKET_DENIED)
        code, out = VERSIONS.get(tuple(cmd), (1, ""))
        return subprocess.CompletedProcess(list(cmd), code, out, "")

    monkeypatch.setattr(mod, "run", run)


def test_socket_permission_on_wsl2_names_wsl_integration(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor, "wsl_kind", lambda: "wsl2")
    socket_denied(monkeypatch, doctor)
    out = lines(doctor)
    i = out.index("✗ Docker is installed, but this user may not use it (permission denied).")
    assert out[i + 1 : i + 3] == [
        "    Turn on WSL integration for this distribution in Docker Desktop",
        "    (Settings › Resources › WSL integration), then close this terminal and open a new"
        " one.",
    ]
    assert not any("daemon isn't answering" in line for line in out)
    assert doctor.main() == 1


def test_socket_permission_on_linux_adds_the_user_to_the_docker_group(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor, "OS", "linux")
    socket_denied(monkeypatch, doctor)
    out = lines(doctor)
    i = out.index("✗ Docker is installed, but this user may not use it (permission denied).")
    assert out[i + 1] == "    sudo usermod -aG docker $USER"
    assert out[i + 2] == "    then log out and back in (or run: newgrp docker)."


def test_no_data_folder_yet_is_no_line(doctor: ModuleType) -> None:
    assert not any("data/" in line for line in lines(doctor))


def test_a_writable_data_folder_passes(doctor: ModuleType) -> None:
    (doctor.DATA_DIR / "sample").mkdir(parents=True)
    assert "✓ data/ writable for the sample data" in lines(doctor)
    assert doctor.main() == 0


@pytest.mark.parametrize("blocked", ["data", "data/sample"])
def test_file_at_a_required_data_path_blocks_the_demo(doctor: ModuleType, blocked: str) -> None:
    path = doctor.DATA_DIR.parent / blocked
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()

    out = lines(doctor)
    i = out.index(
        f"✗ {blocked} exists but isn't a directory, so make dev can't create data/sample."
    )
    assert out[i + 1] == f"    Move {blocked} aside, then run make doctor again."
    assert doctor.main() == 1


@pytest.mark.parametrize("held", ["data", "data/sample"])
def test_a_root_owned_data_folder_says_how_to_take_it_back(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, held: str
) -> None:
    (doctor.DATA_DIR / "sample").mkdir(parents=True)
    root_owned = doctor.DATA_DIR.parent / held
    real = doctor.os.access
    monkeypatch.setattr(
        doctor.os, "access", lambda p, mode: False if Path(p) == root_owned else real(p, mode)
    )
    monkeypatch.setattr(doctor, "OS", "linux")
    out = lines(doctor)
    i = out.index(
        f"✗ {held}/ isn't writable by you (Docker created it as root), so make seed will fail."
    )
    assert out[i + 1] == '    sudo chown -R "$(id -u):$(id -g)" data'
    assert doctor.main() == 1


def test_powershell_is_sent_to_wsl(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor, "wsl_kind", lambda: "windows")
    assert lines(doctor)[1] == "    Open a WSL 2 terminal and run make doctor there."


@pytest.mark.parametrize(
    ("release", "interop", "kind"),
    [
        ("5.15.153.1-microsoft-standard-WSL2", "", "wsl2"),
        ("4.4.0-19041-Microsoft", "", "wsl1"),
        ("4.4.0-19041-Microsoft", "/run/WSL/123_interop", "wsl1"),  # public PR #233
        ("5.10.16.3-microsoft-standard", "/run/WSL/1_interop", "wsl2"),
        ("6.6.36.3-custom-microsoft-WSL2", "", "wsl2"),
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


def test_suggestions_never_land_on_another_variable_or_each_other(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 5442 and 5443 held by something else; OTHOR_ERP_DB_PORT already moved to 5522, which is
    # where 5442's suggestion used to land
    monkeypatch.setenv("OTHOR_ERP_DB_PORT", "5522")
    monkeypatch.setattr(doctor, "port_free", lambda port: port not in {5442, 5443})
    out = lines(doctor)
    assert "    OTHOR_META_DB_PORT=5523 make demo" in out
    assert "    OTHOR_SALES_DW_PORT=5524 make demo" in out
    assert "✓ Port 5522 (OTHOR_ERP_DB_PORT) free for the sample MySQL" in out


def test_a_suggestion_is_a_port_it_checked(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # nothing near 8000 is free: say so, rather than offer 8080 unchecked
    monkeypatch.setattr(doctor, "port_free", lambda port: not 8000 <= port < 8200)
    out = lines(doctor)
    i = out.index("✗ Port 8000 is taken, and no free port is near it.")
    assert out[i + 1] == "    Free it, or set OTHOR_APP_PORT."
    assert not any(line.startswith("    OTHOR_APP_PORT=") for line in out)
    assert doctor.main() == 1


def test_a_suggestion_is_never_past_65535(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", "65500")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 65500)
    out = lines(doctor)
    assert "✗ Port 65500 (OTHOR_APP_PORT) is taken, and no free port is near it." in out
    assert not any("65580" in line for line in out)  # main offered OTHOR_APP_PORT=65580


def test_one_port_is_never_offered_to_two_variables(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 8000 and 8026 held by something else and 8080-8105 too: both searches reach 8106 first
    # (a run before the merge offered OTHOR_APP_PORT=8106 and OTHOR_MAILPIT_PORT=8106)
    held = {8000, 8026, *range(8080, 8106)}
    monkeypatch.setattr(doctor, "port_free", lambda port: port not in held)
    out = lines(doctor)
    assert "    OTHOR_APP_PORT=8106 make demo" in out
    assert "    OTHOR_MAILPIT_PORT=8107 make demo" in out
    offered = [line.split("=")[1].split()[0] for line in out if line.startswith("    OTHOR_")]
    assert len(offered) == len(set(offered)) == 2


def test_a_suggestion_never_lands_on_a_port_set_in_the_env_file(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the test mailbox moved to 8080 in .env; the app's 8000 is taken, so 8080 is the first
    # free port of its search, but the stack will use it
    doctor.ENV_FILE.write_text("OTHOR_MAILPIT_PORT=8080\n")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 8000)
    out = lines(doctor)
    assert out[out.index("✗ Port 8000 is taken. Free it, or run:") + 1] == (
        "    OTHOR_APP_PORT=8081 make demo"
    )
    assert "✓ Port 8080 (OTHOR_MAILPIT_PORT in .env) free for the test mailbox" in out


def test_no_free_port_near_one_set_in_the_env_file_names_the_file(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=65500\n")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 65500)
    out = lines(doctor)
    i = out.index("✗ Port 65500 (OTHOR_APP_PORT in .env) is taken, and no free port is near it.")
    assert out[i + 1] == "    Free it, or change OTHOR_APP_PORT in .env."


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


# str.isdigit() is true for superscripts and full-width digits: int("²") raises, and
# int("８０００") is 8000, which Compose would refuse. Only ASCII digits are a port number.
@pytest.mark.parametrize("value", ["²", "８０００", "٨٠٠٠", "8000²"])
def test_a_non_ascii_digit_is_no_port_number_in_the_shell(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("OTHOR_APP_PORT", value)
    out = lines(doctor)
    assert f"✗ OTHOR_APP_PORT={value!r} isn't a port number." in out
    assert doctor.main() == 1


@pytest.mark.parametrize("value", ["²", "８０００"])
def test_a_non_ascii_digit_is_no_port_number_in_the_env_file(
    doctor: ModuleType, value: str
) -> None:
    doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={value}\n", encoding="utf-8")
    out = lines(doctor)
    assert f"✗ OTHOR_APP_PORT={value!r} in .env isn't a port number." in out
    assert doctor.main() == 1


def ports_checked(mod: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    checked: list[int] = []

    def port_free(port: int) -> bool:
        checked.append(port)
        return True

    monkeypatch.setattr(mod, "port_free", port_free)
    mod.checks()
    return checked


# Each line was checked against `docker compose config` (Compose 5.6): the port it publishes
# for "${OTHOR_APP_PORT:-8000}:8000" with only this text in .env. None: Compose uses 8000.
@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("OTHOR_APP_PORT=8080\n", "8080"),
        ("OTHOR_APP_PORT=8080", "8080"),  # no newline at the end
        ('OTHOR_APP_PORT="8080"\n', "8080"),
        ("OTHOR_APP_PORT='8080' # mine\n", "8080"),
        ("export OTHOR_APP_PORT=8080\n", "8080"),
        ("  OTHOR_APP_PORT = 8080  \n", "8080"),
        ("OTHOR_APP_PORT: 8080\n", "8080"),
        ("OTHOR_APP_PORT=8080 # mine\n", "8080"),
        ("OTHOR_APP_PORT=8080\r\n", "8080"),  # saved by a Windows editor
        ("OTHOR_APP_PORT=8080\nOTHOR_APP_PORT=8081\n", "8081"),  # the later line wins
        ("# OTHOR_APP_PORT=8080\n\nOTHOR_MAILPIT_PORT=9026\n", None),
        ("OTHOR_APP_PORT\n", None),
        ("OTHOR_APP_PORT=\n", ""),
        ("OTHOR_APP_PORT=8080\nOTHOR_APP_PORT=\n", ""),
        ("OTHOR_APP_PORT=8080#mine\n", "8080#mine"),  # Compose refuses this one too
        ('OTHOR_APP_PORT=" 8080 "\n', " 8080 "),  # and this
    ],
)
def test_env_lines_are_read_as_compose_reads_them(text: str, value: str | None) -> None:
    assert _doctor().parse_env(text).get("OTHOR_APP_PORT") == value


# The shell wins whenever it sets the variable, even to nothing (Compose then uses the default).
@pytest.mark.parametrize(
    ("shell", "file", "expected"),
    [
        (None, None, ("", "")),
        (None, "8080", ("8080", "file")),
        (None, "", ("", "")),
        ("9000", None, ("9000", "shell")),
        ("9000", "8080", ("9000", "shell over file")),
        ("8080", "8080", ("8080", "shell")),
        ("", "8080", ("", "shell over file")),
        ("", None, ("", "")),
    ],
)
def test_the_shell_wins_over_the_env_file_as_it_does_for_compose(
    monkeypatch: pytest.MonkeyPatch, shell: str | None, file: str | None, expected: tuple[str, str]
) -> None:
    mod = _doctor()
    monkeypatch.delenv("OTHOR_APP_PORT", raising=False)
    if shell is not None:
        monkeypatch.setenv("OTHOR_APP_PORT", shell)
    from_file = {} if file is None else {"OTHOR_APP_PORT": file}
    assert mod.override("OTHOR_APP_PORT", from_file) == expected


def test_overrides_are_read_from_the_env_file(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # with a byte order mark, as some Windows editors save it
    doctor.ENV_FILE.write_bytes(
        b"\xef\xbb\xbfOTHOR_APP_PORT=9000\nOTHOR_MAILPIT_PORT=\nOTHOR_ERP_DB_PORT=3311\n"
    )
    monkeypatch.setenv("OTHOR_ERP_DB_PORT", "3310")
    assert ports_checked(doctor, monkeypatch) == [9000, 8026, 1026, 5442, 5443, 3310]
    out = lines(doctor)
    assert "✓ Port 9000 (OTHOR_APP_PORT in .env) free for the app" in out
    assert "✓ Port 8026 free for the test mailbox" in out  # an empty value is the default
    assert (
        "✓ Port 3310 (OTHOR_ERP_DB_PORT in your shell, which overrides .env) "
        "free for the sample MySQL"
    ) in out
    assert doctor.main() == 0


def test_a_taken_port_from_the_env_file_says_which_line_to_change(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n")
    monkeypatch.setattr(doctor, "port_free", lambda port: port != 9000)
    out = lines(doctor)
    i = out.index(
        "✗ Port 9000 (OTHOR_APP_PORT in .env) is taken. Free it, or change the line in .env:"
    )
    assert out[i + 1] == "    OTHOR_APP_PORT=9080"
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("text", "problem", "fix"),
    [
        (
            "OTHOR_APP_PORT=80a0\n",
            "✗ OTHOR_APP_PORT='80a0' in .env isn't a port number.",
            "    Set it in .env: OTHOR_APP_PORT=<1-65535>",
        ),
        (
            "OTHOR_APP_PORT=${PORT}\n",  # Compose would fill this in; doctor reads plain numbers
            "✗ OTHOR_APP_PORT='${PORT}' in .env isn't a port number.",
            "    Set it in .env: OTHOR_APP_PORT=<1-65535>",
        ),
        (
            "OTHOR_APP_PORT=8026\n",
            "✗ Port 8026 is set twice.",
            "    Give OTHOR_MAILPIT_PORT a port no other variable uses.",
        ),
    ],
)
def test_bad_values_in_the_env_file(doctor: ModuleType, text: str, problem: str, fix: str) -> None:
    doctor.ENV_FILE.write_text(text)
    out = lines(doctor)
    assert out[out.index(problem) + 1] == fix
    assert doctor.main() == 1


def test_an_env_file_without_read_permission_is_a_problem_not_a_traceback(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    doctor.ENV_FILE.write_text("OTHOR_APP_PORT=9000\n")

    def denied(self: Path, **kwargs: object) -> str:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(type(doctor.ENV_FILE), "read_text", denied)
    out = lines(doctor)
    assert out[out.index("✗ .env can't be read.") + 1] == "    chmod u+r .env"
    assert "✓ Port 8000 free for the app" in out  # the defaults are still checked
    assert doctor.main() == 1


def test_an_env_file_saved_as_utf16_is_named_as_the_problem(doctor: ModuleType) -> None:
    doctor.ENV_FILE.write_bytes("OTHOR_APP_PORT=9000\r\n".encode("utf-16"))  # PowerShell's `>`
    out = lines(doctor)
    i = out.index("✗ .env isn't UTF-8 text, so Docker Compose can't read it.")
    assert out[i + 1] == "    Save it again as UTF-8 (Windows PowerShell's `>` writes UTF-16)."
    assert doctor.main() == 1


def test_a_folder_named_env_is_no_env_file(doctor: ModuleType) -> None:
    doctor.ENV_FILE.mkdir()  # Compose passes over it too
    assert doctor.main() == 0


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
def test_port_free_binds_on_all_interfaces_and_loopback_like_docker(
    monkeypatch: pytest.MonkeyPatch, refuse: bool
) -> None:
    mod = _doctor()
    monkeypatch.setattr(mod, "OS", "linux")
    bound: list[tuple[str, int]] = []
    opts: list[int] = []
    make_socket: Callable[..., _Socket] = lambda *a: _Socket(refuse, bound, opts)  # noqa: E731
    monkeypatch.setattr(mod.socket, "socket", make_socket)
    assert mod.port_free(8000) is not refuse
    expected_hosts = [("0.0.0.0", 8000)] if refuse else [("0.0.0.0", 8000), ("127.0.0.1", 8000)]  # noqa: S104
    assert bound == expected_hosts
    expected_opts = [mod.socket.SO_REUSEADDR] * len(expected_hosts)
    assert opts == expected_opts  # a socket still closing after `make down` is free


def test_port_free_catches_loopback_only_listener(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _doctor()
    monkeypatch.setattr(mod, "OS", "darwin")
    bound: list[tuple[str, int]] = []

    class _LoopbackBusy(_Socket):
        def bind(self, addr: tuple[str, int]) -> None:
            self.bound.append(addr)
            if addr[0] == "127.0.0.1":
                raise OSError(48, "Address already in use")

    make_socket: Callable[..., _LoopbackBusy] = lambda *a: _LoopbackBusy(False, bound, [])  # noqa: E731
    monkeypatch.setattr(mod.socket, "socket", make_socket)
    assert not mod.port_free(8000)
    assert bound == [("0.0.0.0", 8000), ("127.0.0.1", 8000)]  # noqa: S104 - bind check order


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


@pytest.mark.parametrize("source", ["shell", "file"])
def test_oversized_numeric_port_is_rejected(
    doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    value = "9" * 5000

    if source == "shell":
        monkeypatch.setenv("OTHOR_APP_PORT", value)
    else:
        doctor.ENV_FILE.write_text(f"OTHOR_APP_PORT={value}\n")

    out = lines(doctor)
    assert any("isn't a port number." in line for line in out)
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1
