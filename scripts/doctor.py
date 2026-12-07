# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks Docker CLI, daemon, Compose, uv, make, WSL 2 and the stack's
six host ports, including overrides from the environment and .env.

Every failed check provides an actionable fix.
Exits 0 when everything passes, otherwise 1.
Standard library only and no network calls.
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
from pathlib import Path

OS = sys.platform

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
        return subprocess.run(  # noqa: S603
            list(cmd),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def version_in(text: str) -> str:
    """Extract the first dotted version, shortened to major.minor."""
    m = re.search(r"(\d+)\.(\d+)", text)
    return f"{m.group(1)}.{m.group(2)}" if m else "?"


def wsl_kind() -> str:
    """Identify native Windows, WSL 1, WSL 2 or other platforms."""
    if OS == "win32":
        return "windows"

    release = platform.uname().release.lower()

    if "microsoft" not in release:
        return ""

    if "wsl2" in release or "microsoft-standard" in release:
        return "wsl2"

    return "wsl1"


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


def check_docker_cli(kind: str) -> Result:
    """Check whether the Docker CLI is installed and executable."""
    if shutil.which("docker") is None:
        fix = (
            "Install Docker Desktop and turn on WSL integration for this distribution\n"
            "(Settings › Resources › WSL integration)."
            if kind.startswith("wsl")
            else "Install Docker: https://docs.docker.com/get-docker/"
        )

        return Result(False, "Docker isn't installed.", fix)

    out = run(["docker", "--version"])

    if out is None or out.returncode != 0:
        return Result(
            False,
            "Docker CLI is installed but cannot run.",
            "Repair or reinstall Docker, then run docker --version.",
        )

    found = version_in(out.stdout)

    if found == "?":
        return Result(
            False,
            "Docker CLI version could not be identified.",
            "Run docker --version and check your Docker installation.",
        )

    return Result(True, f"Docker CLI {found}")


def check_docker(kind: str) -> Result:
    """Check whether the Docker daemon is reachable."""
    out = run(["docker", "version"])
    text = out.stdout if out else ""

    server = re.search(
        r"^Server:.*?^\s*Version:\s*(\S+)",
        text,
        re.MULTILINE | re.DOTALL,
    )

    if out is None or out.returncode != 0 or not server:
        error = f"{out.stdout}\n{out.stderr}".lower() if out else ""

        if "permission denied" in error and OS == "linux":
            return Result(
                False,
                "Docker daemon access denied.",
                "Check your Docker socket permissions and group membership.\n"
                "Run: groups\n"
                "If appropriate, run: sudo usermod -aG docker $USER\n"
                "Log out and reopen your terminal, then run docker version.\n"
                "Note: Docker group membership grants root-level privileges.",
            )

        if kind.startswith("wsl"):
            fix = (
                "Start Docker Desktop and turn on WSL integration for this distribution\n"
                "(Settings › Resources › WSL integration)."
            )
        elif OS in ("darwin", "win32"):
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

    return Result(
        True,
        f"Docker {version_in(server.group(1))} · daemon answering",
    )


def check_compose() -> Result | None:
    """Check for the modern Docker Compose plugin."""
    if shutil.which("docker") is None:
        return None

    fix = (
        "Update Docker Desktop, or install the plugin: "
        "https://docs.docker.com/compose/install/linux/"
    )

    out = run(["docker", "compose", "version", "--short"])

    if out is None or out.returncode != 0:
        return Result(
            False,
            "Docker Compose v2 (`docker compose`) isn't available.",
            fix,
        )

    found = version_in(out.stdout)

    if found == "?" or int(found.split(".")[0]) < 2:
        return Result(
            False,
            "Docker Compose version is unsupported or unrecognised.",
            fix,
        )

    return Result(
        True,
        f"Compose v2+ plugin {found} (`docker compose`)",
    )


def check_tool(name: str, fix: str) -> Result:
    """Check that a required tool exists and reports its version."""
    if shutil.which(name) is None:
        return Result(False, f"{name} isn't installed.", fix)

    out = run([name, "--version"])

    if out is None or out.returncode != 0:
        return Result(
            False,
            f"{name} is installed but its version command failed.",
            f"Check or repair the installation. {fix}",
        )

    found = version_in(out.stdout)

    if found == "?":
        return Result(
            False,
            f"{name} version could not be identified.",
            f"Run {name} --version and check the installation.",
        )

    return Result(True, f"{name} {found}")


def read_env_ports(path: Path = Path(".env")) -> dict[str, str]:
    """Read literal port overrides from a local .env file."""
    values: dict[str, str] = {}
    allowed = {var for var, _, _ in PORTS}

    try:
        content = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return values

    for line in content.splitlines():
        line = line.strip()

        if not line or line.startswith("#"):
            continue

        if line.startswith("export "):
            line = line[7:].strip()

        key, separator, value = line.partition("=")
        key = key.strip()

        if not separator or key not in allowed:
            continue

        value = value.strip()

        if value.startswith(("'", '"')):
            match = re.fullmatch(
                r"""(['"])(.*?)\1(?:\s+#.*)?""",
                value,
            )
            if match:
                value = match.group(2)
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()

        values[key] = value

    return values


def parse_port(raw: str, default: int) -> int | None:
    """Return a valid TCP port, or None for an invalid override."""
    if not raw:
        return default

    if not raw.isascii() or not raw.isdecimal():
        return None

    digits = raw.lstrip("0")

    if not digits or len(digits) > 5:
        return None

    port = int(digits)

    return port if 1 <= port <= 65535 else None


def port_free(port: int) -> bool:
    """Check whether Docker could publish a port on all IPv4 interfaces."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if OS != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        try:
            s.bind(("0.0.0.0", port))  # noqa: S104
        except OSError:
            return False

    return True


def check_port(
    var: str,
    default: int,
    what: str,
    taken: set[int],
    env_ports: dict[str, str] | None = None,
    reserved: set[int] | None = None,
) -> Result:
    """Validate a configured port and check its availability."""
    env_ports = env_ports or {}
    reserved = reserved or set()

    # Shell environment takes precedence over .env.
    raw = os.environ.get(var, env_ports.get(var, "")).strip()
    port = parse_port(raw, default)

    if port is None:
        return Result(
            False,
            f"{var}={raw!r} isn't a port number.",
            f"Set {var} to an integer between 1 and 65535.",
        )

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

    # Search nearby valid ports without exceeding the TCP port range.
    candidates = range(port + 80, min(port + 180, 65536))

    spare = next(
        (p for p in candidates if p not in taken and p not in reserved and port_free(p)),
        None,
    )

    # Also search below the original port if needed.
    if spare is None:
        spare = next(
            (
                p
                for p in range(max(1024, port - 180), port)
                if p not in taken and p not in reserved and port_free(p)
            ),
            None,
        )

    if spare is None:
        return Result(
            False,
            f"{label} is taken.",
            f"Free the port or set {var} to an unused port.",
            True,
        )

    reserved.add(spare)

    return Result(
        False,
        f"{label} is taken. Free it, or run:",
        f"{var}={spare} make demo",
        True,
    )


def checks() -> list[Result]:
    """Run all preflight checks without changing the system."""
    kind = wsl_kind()
    results: list[Result] = []

    windows = check_windows(kind)

    if windows is not None:
        results.append(windows)

    docker_cli = check_docker_cli(kind)
    results.append(docker_cli)

    if docker_cli.ok:
        results.append(check_docker(kind))

        compose = check_compose()

        if compose is not None:
            results.append(compose)

    results.append(
        check_tool(
            "uv",
            "curl -LsSf https://astral.sh/uv/install.sh | sh",
        )
    )

    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"

    results.append(check_tool("make", make_fix))

    try:
        env_ports = read_env_ports()
    except (OSError, UnicodeError):
        results.append(
            Result(
                False,
                "Unable to read the .env file.",
                "Check .env permissions and ensure it is UTF-8 encoded.",
            )
        )
        return results

    taken: set[int] = set()
    reserved: set[int] = set()

    # Reserve every configured port before suggesting alternatives.
    for var, default, _ in PORTS:
        raw = os.environ.get(var, env_ports.get(var, "")).strip()
        port = parse_port(raw, default)

        if port is not None:
            reserved.add(port)

    results += [
        check_port(var, default, what, taken, env_ports, reserved) for var, default, what in PORTS
    ]

    return results


def report(results: Sequence[Result]) -> str:
    """Format check results and actionable fixes."""
    lines = []

    for r in results:
        lines.append(f"{'✓' if r.ok else '✗'} {r.found}")

        if not r.ok:
            lines += [f"    {fix}" for fix in r.fix.splitlines()]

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
