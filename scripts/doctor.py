# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows with room on the drive that holds Docker Desktop's
disk, and the stack's six host ports) and prints one line per check. Every failed check says
how to fix it. Exits 0 when everything passes.
Standard library only and no network calls, so it runs before anything is installed.
"""

from __future__ import annotations

import io
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass

OS = sys.platform  # "darwin", "linux" or "win32"; a name the tests can swap

# Room a first `make demo` needs on the drive with Docker Desktop's disk (WSL 2): an unfinished
# first build had already grown the disk to 6.4 GB, the sample databases add 1 GB, and uv's
# environment 1 GB more when the clone is inside WSL (whose own disk is on that drive by
# default). A re-run that reused the build cache passed with 9.4 GB free. In GB as Windows
# Explorer counts them.
DISK_GB = 9

# (override variable, default host port, what listens there), as in docker-compose.yml
PORTS = (
    ("OTHOR_APP_PORT", 8000, "the app"),
    ("OTHOR_MAILPIT_PORT", 8026, "the test mailbox"),
    ("OTHOR_SMTP_PORT", 1026, "the test mailbox's SMTP"),
    ("OTHOR_META_DB_PORT", 5442, "the metadata Postgres"),
    ("OTHOR_SALES_DW_PORT", 5443, "the sample PostgreSQL"),
    ("OTHOR_ERP_DB_PORT", 3307, "the sample MySQL"),
)


@dataclass(frozen=True)
class Result:
    ok: bool
    found: str
    fix: str = ""  # shown under a failed check, one command or setting per line
    port_taken: bool = False  # `make down` frees it when the holder is Othor AI itself


def run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str] | None:
    """Run a local command; None when it can't start or hangs. Bytes that aren't UTF-8 are
    replaced, not raised: cmd.exe answers in the console's code page (José → Jos�)."""
    try:
        return subprocess.run(  # noqa: S603 - fixed commands from this file
            list(cmd), capture_output=True, text=True, errors="replace", timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def version_in(text: str) -> str:
    """The first dotted version in a tool's output, shortened to major.minor."""
    m = re.search(r"(\d+)\.(\d+)", text)
    return f"{m.group(1)}.{m.group(2)}" if m else "?"


def wsl_kind() -> str:
    """'wsl2', 'wsl1', 'windows' (PowerShell or cmd) or '' (Linux or macOS)."""
    if OS == "win32":
        return "windows"
    release = platform.uname().release.lower()
    if "microsoft" not in release:
        return ""
    # WSL 2 runs a real kernel ("...-microsoft-standard-WSL2"); WSL 1 has no WSL_INTEROP socket
    return "wsl2" if "wsl2" in release or os.environ.get("WSL_INTEROP") else "wsl1"


def check_windows(kind: str) -> Result | None:
    if kind == "windows":
        return Result(
            False,
            "Running in PowerShell or cmd, which won't run the Makefile.",
            "Open a WSL 2 terminal and run make doctor there.",
        )
    if kind == "wsl1":
        return Result(
            False,
            "Running in WSL 1. Convert it in PowerShell:",
            "wsl --set-version <distro> 2",
        )
    if kind == "wsl2":
        return Result(True, "WSL 2")
    return None  # Linux or macOS: nothing to check


def check_docker(kind: str) -> Result:
    if shutil.which("docker") is None:
        fix = (
            "Install Docker Desktop and turn on WSL integration for this distribution\n"
            "(Settings › Resources › WSL integration)."
            if kind.startswith("wsl")
            else "Install Docker: https://docs.docker.com/get-docker/"
        )
        return Result(False, "Docker isn't installed.", fix)
    out = run(["docker", "version"])
    text = out.stdout if out else ""
    server = re.search(r"^Server:.*?^\s*Version:\s*(\S+)", text, re.MULTILINE | re.DOTALL)
    if not out or out.returncode != 0 or not server:
        if kind.startswith("wsl"):
            fix = (
                "Start Docker Desktop and turn on WSL integration for this distribution\n"
                "(Settings › Resources › WSL integration)."
            )
        elif OS == "darwin":
            fix = (
                "Start Docker Desktop, wait for it to say it's running, then run make doctor again."
            )
        else:
            fix = "sudo systemctl start docker"
        return Result(False, "Docker is installed but its daemon isn't answering.", fix)
    return Result(True, f"Docker {version_in(server.group(1))} · daemon answering")


def check_compose() -> Result | None:
    if shutil.which("docker") is None:
        return None  # the Docker line already says what to install
    out = run(["docker", "compose", "version", "--short"])
    if not out or out.returncode != 0:
        return Result(
            False,
            "Docker Compose v2 (`docker compose`) isn't available.",
            "Update Docker Desktop, or install the plugin: "
            "https://docs.docker.com/compose/install/linux/",
        )
    return Result(True, f"Compose v2 plugin {version_in(out.stdout)} (`docker compose`)")


def windows_env() -> dict[str, str]:
    """Windows' own environment, asked from WSL; empty when WSL can't start Windows programs."""
    out = run(["cmd.exe", "/d", "/c", "set"])  # /d: skip the user's AutoRun commands
    if not out or out.returncode != 0:
        return {}
    pairs = (line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    return {name: value.strip() for name, value in pairs}


def docker_desktop_disk() -> tuple[str, str] | None:
    """Docker Desktop's disk where it puts it, under %LOCALAPPDATA%\\Docker\\wsl (images, build
    cache and volumes all live in it): its Windows path and the same file in WSL. None when it
    isn't there, because it hasn't been created yet or was moved (Disk image location)."""
    local = windows_env().get("LOCALAPPDATA")
    if not local:
        return None
    disk = local + r"\Docker\wsl\disk\docker_data.vhdx"
    out = run(["wslpath", "-u", disk])  # C:\Users\… → /mnt/c/Users/…
    path = out.stdout.strip() if out and out.returncode == 0 else ""
    return (disk, path) if path and os.path.isfile(path) else None


def check_disk(kind: str) -> Result | None:
    if kind != "wsl2":
        return None  # WSL 2 hides it: `df` there shows the virtual disk's 1 TB, not the drive
    found = docker_desktop_disk()
    if found is None:
        return None  # nothing to measure, and no guessing where the disk went
    disk, path = found
    free = round(shutil.disk_usage(path).free / 2**30, 1)  # judged as shown: 8.96 is "9 GB"
    drive = disk[:2].upper()
    where = f"{free:g} GB free on {drive}, where Docker Desktop keeps its disk"
    if free >= DISK_GB:
        return Result(True, where)
    return Result(
        False,
        f"Only {where}; a first make demo needs about {DISK_GB} GB.",
        f"Free up space on {drive}, or move Docker's disk to a drive with more room\n"
        "(Docker Desktop › Settings › Resources › Advanced › Disk image location).",
    )


def check_tool(name: str, fix: str) -> Result:
    if shutil.which(name) is None:
        return Result(False, f"{name} isn't installed.", fix)
    out = run([name, "--version"])
    found = version_in(out.stdout if out else "")
    return Result(True, f"{name} {found}")


def port_free(port: int) -> bool:
    """True when Docker could publish the port: binds all interfaces with SO_REUSEADDR, as
    Docker does, so a socket still closing after `make down` doesn't count as taken."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if OS != "win32":  # on Windows SO_REUSEADDR would let the bind steal a port in use
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))  # noqa: S104 - a bind test, closed at once
        except OSError:
            return False
    return True


def check_port(var: str, default: int, what: str, taken: set[int]) -> Result:
    raw = os.environ.get(var, "").strip()
    if raw and not (raw.isdigit() and 1 <= int(raw) <= 65535):
        return Result(False, f"{var}={raw!r} isn't a port number.", f"export {var}=<1-65535>")
    port = int(raw) if raw else default
    label = f"Port {port}" + (f" ({var})" if raw else "")
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    spare = next((p for p in range(port + 80, port + 180) if port_free(p)), port + 80)
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [
        r for r in (check_windows(kind), check_docker(kind), check_compose(), check_disk(kind)) if r
    ]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    taken: set[int] = set()
    results += [check_port(var, default, what, taken) for var, default, what in PORTS]
    return results


def report(results: Sequence[Result]) -> str:
    lines = []
    for r in results:
        lines.append(f"{'✓' if r.ok else '✗'} {r.found}")
        lines += [f"    {fix}" for fix in r.fix.splitlines()] if not r.ok else []
    problems = sum(not r.ok for r in results)
    if any(r.port_taken for r in results):
        lines.append("If Othor AI is already running, `make down` stops it and frees its ports.")
    if problems:
        lines.append(f"{problems} problem{'s' if problems > 1 else ''} found.")
    else:
        lines.append("All good. Run make demo.")
    return "\n".join(lines)


def main() -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")  # PowerShell's code page can't print ✓ or ✗
    results = checks()
    print(report(results))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
