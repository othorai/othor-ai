# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes.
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
    fix: str = ""
    port_taken: bool = False


def run(cmd: Sequence[str]) -> subprocess.CompletedProcess[str] | None:
    """Run a local command; None when it can't start or hangs."""
    try:
        return subprocess.run(  # noqa: S603 - fixed local commands only
            list(cmd),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def version_in(text: str) -> str:
    """The first dotted version in the tool's output, shortened to major.minor."""
    m = re.search(r"(\d+)\.(\d+)", text)
    return f"{m.group(1)}.{m.group(2)}" if m else "?"


def wsl_kind() -> str:
    """'wsl2', 'wsl1', 'windows' (PowerShell or cmd) or '' (Linux or macOS)."""
    if OS == "win32":
        return "windows"
    release = platform.uname().release.lower()
    if "microsoft" not in release:
        return ""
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
    return None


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
    server = re.search(
        r"^Server:.*?^\s*Version:\s*(\S+)",
        text,
        re.MULTILINE | re.DOTALL,
    )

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
        return Result(
            False,
            "Docker is installed but its daemon isn't answering.",
            fix,
        )

    return Result(True, f"Docker {version_in(server.group(1))} · daemon answering")


def check_compose() -> Result | None:
    if shutil.which("docker") is None:
        return None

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
    if not out or out.returncode != 0:
        return Result(
            False,
            f"{name} is installed but its version command failed.",
            f"Check the {name} installation and run make doctor again.",
        )

    found = version_in(out.stdout + out.stderr)
    return Result(True, f"{name} {found}")


def port_free(port: int) -> bool:
    """True when a socket can bind the requested host port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if OS != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))  # noqa: S104 - a bind test, closed at once
        except OSError:
            return False
    return True


def dotenv_values(path: str = ".env") -> dict[str, str]:
    """Read simple KEY=value entries from a .env file."""
    values: dict[str, str] = {}

    try:
        with open(path, encoding="utf-8") as file:
            lines = file.readlines()
    except OSError:
        return values

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        if line.startswith("export "):
            line = line[7:].lstrip()

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()

        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()

        if key:
            values[key] = value

    return values


def check_port(var: str, default: int, what: str, taken: set[int]) -> Result:
    raw = os.environ.get(var)

    # Environment variables take precedence over .env, matching Compose's usual precedence.
    if raw is None:
        raw = dotenv_values().get(var, "")

    raw = raw.strip()

    if raw and not (raw.isdigit() and 1 <= int(raw) <= 65535):
        return Result(
            False,
            f"{var}={raw!r} isn't a port number.",
            f"export {var}=<1-65535>",
        )

    port = int(raw) if raw else default
    label = f"Port {port}" + (f" ({var})" if raw else "")

    if port in taken:
        return Result(
            False,
            f"{label} is set twice.",
            f"Give {var} a port no other variable uses.",
        )

    taken.add(port)

    if port_free(port):
        return Result(True, f"{label} free for {what}")

    spare = next(
        (p for p in range(port + 80, min(port + 180, 65536)) if port_free(p)),
        None,
    )
    if spare is None:
        return Result(
            False,
            f"{label} is taken and no nearby free port was found.",
            f"Set {var} to another unused port between 1 and 65535.",
            True,
        )

    return Result(
        False,
        f"{label} is taken. Free it, or run:",
        f"{var}={spare} make demo",
        True,
    )


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]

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
        if not r.ok:
            lines.extend(f"    {fix}" for fix in r.fix.splitlines())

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
        sys.stdout.reconfigure(encoding="utf-8")

    results = checks()
    print(report(results))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
