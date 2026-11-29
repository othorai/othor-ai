# SPDX-License-Identifier: Apache-2.0
"""Check this machine can run `make demo`, before it fails halfway with a Docker error.

    make doctor
    python scripts/doctor.py

One line per check, ✓ or ✗, and every ✗ carries the command that fixes it (the same wording as the
README's "See it in 5 minutes"). Exit 0 only when every check passes. Standard library only, no
network calls, so it runs before `uv sync` has installed anything.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

OK, BAD = "✓", "✗"

# host port -> (what uses it, the variable that moves it); the same six as docker-compose.yml
PORTS: tuple[tuple[int, str, str], ...] = (
    (8000, "the app", "OTHOR_APP_PORT"),
    (8026, "the mail catcher (Mailpit)", "OTHOR_MAILPIT_PORT"),
    (1026, "SMTP", "OTHOR_SMTP_PORT"),
    (5442, "the metadata Postgres", "OTHOR_META_DB_PORT"),
    (5443, "the sample PostgreSQL", "OTHOR_SALES_DW_PORT"),
    (3307, "the sample MySQL", "OTHOR_ERP_DB_PORT"),
)

Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    fix: str = ""


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a command, never raising: a missing binary or a hang is just a failed check."""
    try:
        return subprocess.run(  # noqa: S603
            cmd, capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))


def check_tool(name: str, fix: str, which: Callable[[str], str | None] = shutil.which) -> Check:
    return Check(f"{name} is installed", which(name) is not None, fix)


def check_docker_daemon(runner: Runner = run) -> Check:
    out = runner(["docker", "version"])
    has_server = any(line.strip().startswith("Server") for line in out.stdout.splitlines())
    return Check(
        "Docker is running (docker version shows a Server section)",
        out.returncode == 0 and has_server,
        "start Docker Desktop (or `sudo systemctl start docker`), then run `docker version`; "
        "on Windows turn on WSL integration for this distribution (Settings › Resources "
        "› WSL integration)",
    )


def check_compose(runner: Runner = run) -> Check:
    out = runner(["docker", "compose", "version"])
    v2 = out.returncode == 0 and "version" in out.stdout.lower()
    return Check(
        "Docker Compose v2 is available",
        v2,
        "install Docker with Compose v2 (Docker Desktop includes it; on Linux install the "
        "docker-compose-plugin package)",
    )


def wsl_generation(proc_version: str) -> int | None:
    """2 or 1 inside WSL, None outside it. The WSL 2 kernel string says 'microsoft-standard-WSL2';
    WSL 1 reports a Windows build with a capital-M 'Microsoft'."""
    low = proc_version.lower()
    if "microsoft" not in low:
        return None
    return 2 if "wsl2" in low else 1


def check_platform(
    platform: str = sys.platform,
    proc_version: Callable[[], str] = lambda: Path("/proc/version").read_text(),
) -> Check | None:
    """Windows only: the Makefile needs a WSL 2 terminal. None where this does not apply."""
    if platform == "win32":
        return Check(
            "running inside WSL 2, not PowerShell or cmd",
            False,
            "open a WSL 2 terminal and run it there; if you have no distribution yet, "
            "`wsl --install` in PowerShell, then `wsl -l -v` should show VERSION 2",
        )
    if platform.startswith("linux"):
        try:
            gen = wsl_generation(proc_version())
        except OSError:
            return None
        if gen == 1:
            return Check(
                "WSL is version 2",
                False,
                "`wsl --set-version <distro> 2` in PowerShell converts it (`wsl -l -v` lists it)",
            )
        if gen == 2:
            return Check("WSL is version 2", True)
    return None


def port_in_use(port: int, sock_factory: Callable[[], socket.socket] = socket.socket) -> bool:
    """True when something already holds the port. Docker publishes on every interface, so we
    try to bind the same way it will."""
    s = sock_factory()
    try:
        s.bind(("0.0.0.0", port))  # noqa: S104
    except OSError:
        return True
    finally:
        s.close()
    return False


def host_port(default: int, var: str, env: Mapping[str, str]) -> int:
    raw = env.get(var, "").strip()
    return int(raw) if raw.isdigit() else default


def check_ports(
    env: Mapping[str, str] = os.environ,
    in_use: Callable[[int], bool] = port_in_use,
) -> list[Check]:
    checks = []
    for default, what, var in PORTS:
        port = host_port(default, var, env)
        checks.append(
            Check(
                f"port {port} is free ({what})",
                not in_use(port),
                f"something is using it: stop that, or pick another with `{var}=<free port> "
                f"make demo`. If it is Othor's own stack from an earlier run, `make down`",
            )
        )
    return checks


def collect(
    env: Mapping[str, str] = os.environ,
    runner: Runner = run,
    which: Callable[[str], str | None] = shutil.which,
    in_use: Callable[[int], bool] = port_in_use,
    platform: str = sys.platform,
    proc_version: Callable[[], str] = lambda: Path("/proc/version").read_text(),
) -> list[Check]:
    checks: list[Check] = []
    plat = check_platform(platform, proc_version)
    if plat is not None:
        checks.append(plat)
    checks.append(
        check_tool(
            "make",
            "`sudo apt install make` on Ubuntu or Debian, `xcode-select --install` on macOS",
            which,
        )
    )
    checks.append(
        check_tool(
            "uv",
            "install it from https://docs.astral.sh/uv/ (`curl -LsSf https://astral.sh/uv/"
            "install.sh | sh`)",
            which,
        )
    )
    if which("docker") is None:
        checks.append(
            Check(
                "docker is installed",
                False,
                "install Docker Desktop (Windows, macOS) or Docker Engine with the compose "
                "plugin (Linux), then run `docker version`",
            )
        )
    else:
        checks.append(Check("docker is installed", True))
        checks.append(check_docker_daemon(runner))
        checks.append(check_compose(runner))
    checks.extend(check_ports(env, in_use))
    return checks


def render(checks: list[Check]) -> str:
    lines = []
    for c in checks:
        lines.append(f"{OK if c.ok else BAD} {c.name}")
        if not c.ok:
            lines.append(f"    fix: {c.fix}")
    failed = sum(not c.ok for c in checks)
    lines.append("")
    lines.append(
        "All good. Run `make demo`."
        if not failed
        else f"{failed} thing{'s' if failed != 1 else ''} to fix, then run `make doctor` again."
    )
    return "\n".join(lines)


def main() -> int:
    checks = collect()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    print(render(checks))
    return 0 if all(c.ok for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
