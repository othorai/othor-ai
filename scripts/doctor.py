# SPDX-License-Identifier: Apache-2.0
"""Preflight check for a first-time self-hoster: run it before `make demo`.

    python3 scripts/doctor.py     # or: make doctor

One line per check, a tick or a cross, and for every cross the command that fixes it.
Exit 0 when everything passes, 1 otherwise. Standard library only, no network calls.
"""

from __future__ import annotations

import errno
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

# (what it is, override variable, default host port): the ports `make demo` publishes
PORTS: tuple[tuple[str, str, int], ...] = (
    ("app", "OTHOR_APP_PORT", 8000),
    ("mail web", "OTHOR_MAILPIT_PORT", 8026),
    ("mail SMTP", "OTHOR_SMTP_PORT", 1026),
    ("metadata Postgres", "OTHOR_META_DB_PORT", 5442),
    ("sample PostgreSQL", "OTHOR_SALES_DW_PORT", 5443),
    ("sample MySQL", "OTHOR_ERP_DB_PORT", 3307),
)

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


@dataclass
class Result:
    ok: bool
    message: str
    fix: list[str] = field(default_factory=list)
    unknown: bool = False  # could not be decided: shown as "?" with a hint, does not fail the run


def run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)  # noqa: S603 - fixed argv, no shell


def _version(text: str) -> str:
    m = re.search(r"\d+(?:\.\d+)+", text)
    return m.group(0) if m else "unknown version"


def _compose_ok(text: str) -> bool:
    """Compose v2 or newer (the plugin now reports v5.x, so do not match "2." only)."""
    m = re.search(r"v?(\d+)\.\d+", text)
    return m is not None and int(m.group(1)) >= 2


def check_docker(runner: Runner = run, which: Callable[[str], str | None] = shutil.which) -> Result:
    """Docker installed, daemon answering (a Server section), Compose v2 present."""
    if which("docker") is None:
        return Result(
            False,
            "Docker is not installed.",
            [
                "Install Docker Desktop (Windows, macOS) or Docker Engine (Linux),",
                "then turn on WSL integration for your distribution on Windows.",
            ],
        )
    try:
        info = runner(["docker", "version"])
    except (OSError, subprocess.TimeoutExpired):
        info = None
    if info is None or info.returncode != 0 or "Server" not in info.stdout:
        return Result(
            False,
            "Docker is installed but the daemon is not answering.",
            [
                "Start Docker Desktop and wait until it says it is running.",
                "On Windows, also turn on Settings > Resources > WSL integration for this distribution.",
            ],
        )
    try:
        comp = runner(["docker", "compose", "version"])
    except (OSError, subprocess.TimeoutExpired):
        comp = None
    if comp is None or comp.returncode != 0 or not _compose_ok(comp.stdout):
        return Result(
            False,
            "Docker Compose v2 is missing.",
            [
                "Update Docker Desktop, or install the Compose plugin:",
                "  https://docs.docker.com/compose/install/",
            ],
        )
    server = re.search(r"Server:.*?Version:\s*(\S+)", info.stdout, re.S)
    ver = server.group(1) if server else _version(info.stdout)
    return Result(True, f"Docker {ver} · daemon answering · Compose {_version(comp.stdout)}")


def check_tools(runner: Runner = run, which: Callable[[str], str | None] = shutil.which) -> Result:
    """uv and make on PATH, with their versions."""
    missing = [t for t in ("uv", "make") if which(t) is None]
    if not missing:
        found = []
        for tool in ("uv", "make"):
            try:
                out = runner([tool, "--version"]).stdout
            except (OSError, subprocess.TimeoutExpired):
                out = ""
            found.append(f"{tool} {_version(out)}" if _version(out) != "unknown version" else tool)
        return Result(True, " · ".join(found))
    fix = []
    if "make" in missing:
        fix.append("sudo apt install make        # Ubuntu / WSL; macOS: xcode-select --install")
    if "uv" in missing:
        fix.append("Install uv: https://docs.astral.sh/uv/")
    return Result(False, f"Not installed: {', '.join(missing)}.", fix)


def check_wsl(
    system: str | None = None,
    release: str | None = None,
    environ: dict[str, str] | None = None,
) -> Result | None:
    """On Windows, the Makefile needs a WSL 2 terminal. None means not applicable."""
    system = system or platform.system()
    env = os.environ if environ is None else environ
    if system == "Windows":
        return Result(
            False,
            "Running in native Windows. make demo needs a WSL 2 terminal.",
            [
                "Open your Linux distribution in WSL 2 (wsl -l -v should show VERSION 2)",
                "and run the commands there.",
            ],
        )
    release = platform.release() if release is None else release
    low = release.lower()
    if system != "Linux" or (
        "microsoft" not in low and "wsl" not in low and "WSL_DISTRO_NAME" not in env
    ):
        return None
    if "wsl2" in low or "microsoft-standard" in low:
        return Result(True, "WSL 2")
    if re.fullmatch(r"4\.4\.\d+-\d+-microsoft", low):  # the fixed WSL 1 kernel string
        return Result(
            False,
            "Running in WSL 1. Convert it in PowerShell:",
            ["wsl --set-version <distro> 2"],
        )
    return Result(
        True,
        "Running in WSL, but the version could not be confirmed.",
        [
            "In PowerShell run: wsl -l -v   (your distribution should show VERSION 2)",
            "If it shows 1: wsl --set-version <distro> 2",
        ],
        unknown=True,
    )


def port_in_use(port: int) -> bool:
    """True if Docker could not publish this host port.

    Docker publishes on every interface (`"8000:8000"` in docker-compose.yml), so try to bind
    0.0.0.0, like Docker does. That also catches a listener on 127.0.0.1 only. IPv6 is tried
    best effort: a host without IPv6 is not an error. Permission denied counts as taken.
    """
    for family, host in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):  # noqa: S104
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                if os.name != "nt":  # as Docker does; on Windows it would allow stealing a port
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if family == socket.AF_INET6:
                    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                s.bind((host, port))
        except OSError as err:
            if err.errno in (errno.EADDRINUSE, errno.EACCES, getattr(errno, "WSAEADDRINUSE", -1)):
                return True
            if family == socket.AF_INET:
                return True  # IPv4 bind failed for another reason: Docker would fail too
    return False


def check_ports(
    environ: dict[str, str] | None = None,
    in_use: Callable[[int], bool] = port_in_use,
) -> list[Result]:
    env = os.environ if environ is None else environ
    results = []
    for name, var, default in PORTS:
        raw = env.get(var, "")
        try:
            port = int(raw) if raw else default
            if not 1 <= port <= 65535:
                raise ValueError(raw)
        except ValueError:
            results.append(
                Result(False, f"{var}={raw!r} is not a port number (1-65535).", [f"unset {var}"])
            )
            continue
        if in_use(port):
            alt = port + 80
            results.append(
                Result(
                    False,
                    f"Port {port} ({name}) is taken. Free it, or run:",
                    [f"{var}={alt} make demo"],
                )
            )
        else:
            results.append(Result(True, f"Port {port} free ({name})"))
    return results


def collect() -> list[Result]:
    results = [check_docker(), check_tools()]
    wsl = check_wsl()
    if wsl is not None:
        results.append(wsl)
    results.extend(check_ports())
    return results


def render(results: Sequence[Result]) -> str:
    lines = []
    for r in results:
        mark = "?" if r.unknown else "✓" if r.ok else "✗"
        lines.append(f"{mark} {r.message}")
        lines.extend(f"    {f}" for f in r.fix)
    bad = sum(not r.ok for r in results)
    lines.append(
        "All checks passed. Run: make demo"
        if bad == 0
        else f"{bad} problem{'s' if bad != 1 else ''} found."
    )
    return "\n".join(lines)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    results = collect()
    print(render(results))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
