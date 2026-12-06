# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports, moved by `OTHOR_*_PORT`
in the shell or in .env as Compose reads them) and prints one line per check. Every failed check says how to fix it. Exits 0 when everything passes.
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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

OS = sys.platform  # "darwin", "linux" or "win32"; a name the tests can swap
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"  # `make dev` creates it; Compose reads it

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
    """Run a local command; None when it can't start or hangs."""
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True, timeout=20, check=False)  # noqa: S603 - fixed commands from this file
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
    # every WSL 2 kernel says "microsoft-standard" ("5.15.153.1-microsoft-standard-WSL2", older
    # ones "4.19.104-microsoft-standard"); WSL 1's is "4.4.0-19041-Microsoft"
    return "wsl2" if "microsoft-standard" in release or "wsl2" in release else "wsl1"


def dotenv(path: Path | None = None) -> dict[str, str]:
    """The `KEY=value` lines of the project's .env, which Compose reads for `${OTHOR_*_PORT}`:
    comments, blank lines, `export `, quotes and a trailing ` # comment` are handled as it does."""
    try:
        text = (path or ENV_FILE).read_text(encoding="utf-8")
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        values[key.strip()] = value
    return values


def windows_ports() -> set[int]:
    """Ports Windows programs listen on. Inside WSL 2 a bind can't see them, but Docker Desktop
    publishes on the Windows side, so `make demo` collides with them there."""
    out = run(["netstat.exe", "-a", "-n", "-p", "TCP"])
    if not out or out.returncode != 0:
        return set()
    # a listening row's far end is port 0 ("0.0.0.0:0"); its state word is translated, so unused
    return {int(p) for p in re.findall(r"^\s*TCP\s+\S+:(\d+)\s+\S+:0\s", out.stdout, re.M)}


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
        if out and "permission denied" in f"{out.stdout}{out.stderr}".lower():
            return Result(
                False,
                "Docker is running, but your user isn't allowed to use it.",
                "sudo usermod -aG docker $USER\nThen sign out and back in.",
            )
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


def check_tool(name: str, fix: str) -> Result:
    if shutil.which(name) is None:
        return Result(False, f"{name} isn't installed.", fix)
    out = run([name, "--version"])
    found = version_in(out.stdout if out else "")
    return Result(True, f"{name} {found}")


def port_free(port: int) -> bool:
    """True when Docker could publish the port: binds all interfaces with SO_REUSEADDR, as
    Docker does, so a socket still closing after `make down` doesn't count as taken. Loopback
    is tried too: on macOS the wildcard bind succeeds while a program holds 127.0.0.1 alone."""
    for host in ("0.0.0.0", "127.0.0.1"):  # noqa: S104 - bind tests, closed at once
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if OS != "win32":  # on Windows SO_REUSEADDR would let the bind steal a port in use
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
            except OSError:
                return False
    return True


def check_port(
    var: str,
    default: int,
    what: str,
    taken: set[int],
    file_env: Mapping[str, str],
    windows: set[int],
) -> Result:
    # the shell wins over .env, as in Compose; an empty value means the default
    raw, where = os.environ.get(var), ""
    if raw is None:
        raw, where = file_env.get(var, ""), " in .env"
    raw = raw.strip()
    if raw and not (raw.isdigit() and 1 <= int(raw) <= 65535):
        fix = f"Fix {var} in .env" if where else f"export {var}=<1-65535>"
        return Result(False, f"{var}={raw!r}{where} isn't a port number.", fix)
    port = int(raw) if raw else default
    label = f"Port {port}" + (f" ({var}{where})" if raw else "")
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port not in windows and port_free(port):
        return Result(True, f"{label} free for {what}")
    held = " by a Windows program" if port in windows else ""
    spare = next(
        (p for p in range(port + 80, port + 180) if p not in windows and port_free(p)), port + 80
    )
    return Result(
        False, f"{label} is taken{held}. Free it, or run:", f"{var}={spare} make demo", True
    )


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    taken: set[int] = set()
    file_env, windows = dotenv(), windows_ports() if kind == "wsl2" else set()
    results += [
        check_port(var, default, what, taken, file_env, windows) for var, default, what in PORTS
    ]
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
