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
from types import ModuleType, SimpleNamespace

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
def doctor(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """A machine where everything passes: tools installed, daemon up, macOS, ports free."""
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


WIN_ENV = (
    "ALLUSERSPROFILE=C:\\ProgramData\n"
    "APPDATA=C:\\Users\\Ann\\AppData\\Roaming\n"
    "LOCALAPPDATA=C:\\Users\\Ann\\AppData\\Local\n"
    "SystemDrive=C:\n"
)
DOCKER_DISK = r"C:\Users\Ann\AppData\Local\Docker\wsl\disk\docker_data.vhdx"
GIB = 2**30


class Windows:
    """The Windows side of WSL 2, faked: each drive is a folder under tmp_path."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.env: str | None = WIN_ENV  # what `cmd.exe /d /c set` prints; None: no interop
        self.free_gb = 48.0
        self.measured: list[Path] = []
        self.commands: list[list[str]] = []

    def path(self, windows: str) -> Path:
        """C:\\Users\\Ann → <tmp_path>/c/Users/Ann, as wslpath maps it to /mnt/c/Users/Ann."""
        return self.root / windows[0].lower() / windows[3:].replace("\\", "/")

    def add(self, windows: str) -> None:
        file = self.path(windows)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()


@pytest.fixture
def windows(doctor: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Windows:
    """WSL 2 where everything passes and Docker Desktop's disk is on C:, with 48 GB free."""
    win = Windows(tmp_path)
    win.add(DOCKER_DISK)
    monkeypatch.setattr(doctor, "wsl_kind", lambda: "wsl2")

    def run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str] | None:
        win.commands.append(list(cmd))
        if list(cmd) == ["cmd.exe", "/d", "/c", "set"]:
            return None if win.env is None else subprocess.CompletedProcess(cmd, 0, win.env, "")
        if list(cmd[:2]) == ["wslpath", "-u"]:
            return subprocess.CompletedProcess(cmd, 0, f"{win.path(cmd[2])}\n", "")
        if tuple(cmd) in VERSIONS:
            code, out = VERSIONS[tuple(cmd)]
            return subprocess.CompletedProcess(cmd, code, out, "")
        return None

    def disk_usage(path: str) -> SimpleNamespace:
        win.measured.append(Path(path))
        return SimpleNamespace(total=500 * GIB, used=0, free=int(win.free_gb * GIB))

    monkeypatch.setattr(doctor, "run", run)
    monkeypatch.setattr(doctor.shutil, "disk_usage", disk_usage)
    return win


def test_wsl2_measures_the_drive_that_holds_docker_desktops_disk(
    doctor: ModuleType, windows: Windows
) -> None:
    out = lines(doctor)
    assert out[:4] == [
        "✓ WSL 2",
        "✓ Docker 27.3 · daemon answering",
        "✓ Compose v2 plugin 2.29 (`docker compose`)",
        "✓ 48 GB free on C:, where Docker Desktop keeps its disk",
    ]
    # the Windows drive behind the disk, not `/` inside WSL (which shows the virtual 1 TB)
    assert windows.measured == [windows.path(DOCKER_DISK)]
    assert doctor.main() == 0


def test_a_drive_without_room_fails_with_the_fix(doctor: ModuleType, windows: Windows) -> None:
    windows.free_gb = 0.49  # C: when a first build stopped with an input/output error
    out = lines(doctor)
    i = out.index(
        "✗ Only 0.5 GB free on C:, where Docker Desktop keeps its disk; "
        "a first make demo needs about 9 GB."
    )
    assert out[i + 1 : i + 3] == [
        "    Free up space on C:, or move Docker's disk to a drive with more room",
        "    (Docker Desktop › Settings › Resources › Advanced › Disk image location).",
    ]
    assert out[-1] == "1 problem found."
    assert doctor.main() == 1


@pytest.mark.parametrize(
    ("free_gb", "line"),
    [
        (8.94, "✗ Only 8.9 GB free on C:"),
        (8.96, "✓ 9 GB free on C:"),  # never "Only 9.0 GB free … needs about 9 GB"
        (9.42, "✓ 9.4 GB free on C:"),  # a re-run that reused the build cache passed with this
    ],
)
def test_pass_or_fail_agrees_with_the_number_shown(
    doctor: ModuleType, windows: Windows, free_gb: float, line: str
) -> None:
    windows.free_gb = free_gb
    assert any(row.startswith(line) for row in lines(doctor))


@pytest.mark.parametrize("case", ["no interop", "no disk there", "not WSL 2"])
def test_no_disk_line_when_there_is_nothing_to_measure(
    doctor: ModuleType, windows: Windows, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    if case == "no interop":
        windows.env = None  # [interop] enabled=false in wsl.conf, or cmd.exe not on PATH
    elif case == "no disk there":
        windows.path(DOCKER_DISK).unlink()  # Docker Desktop never started, or its disk was moved
    else:
        monkeypatch.setattr(doctor, "wsl_kind", lambda: "")  # Linux or macOS
    out = lines(doctor)
    assert not any("Docker Desktop keeps its disk" in line for line in out)
    assert windows.measured == []
    assert doctor.main() == 0
    if case == "not WSL 2":
        assert not any(cmd[0] == "cmd.exe" for cmd in windows.commands)


def test_run_survives_output_in_a_windows_code_page() -> None:
    """cmd.exe prints a user name like José in code page 437 (é is byte 0x82), not UTF-8."""
    mod = _doctor()
    out = mod.run([sys.executable, "-c", r"import sys; sys.stdout.buffer.write(b'Jos\x82')"])
    assert out is not None
    assert out.stdout.startswith("Jos")


def test_make_doctor_target_has_help() -> None:
    text = (ROOT / "Makefile").read_text()
    assert "\ndoctor:  ## " in text
    assert "scripts/doctor.py" in text
