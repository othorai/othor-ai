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
from pathlib import Path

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

# Resolve .env from the repository, not from the caller's current working directory.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
PORT_VARIABLES = frozenset(var for var, _, _ in PORTS)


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


def _dotenv_value(raw: str) -> str:
    """Parse a simple .env value, preserving # inside quotes."""
    value = raw.strip()
    if not value or value.startswith("#"):
        return ""

    if value[0] in {"'", '"'}:
        closing = value.find(value[0], 1)
        if closing == -1:
            return value
        trailing = value[closing + 1 :].strip()
        if trailing and not trailing.startswith("#"):
            return value
        return value[1:closing]

    comment = re.search(r"\s+#", value)
    if comment:
        value = value[: comment.start()]
    return value.strip()


def load_dotenv() -> dict[str, str]:
    """Read only the six supported port overrides from the repository's .env file.

    Missing, unreadable, or non-UTF-8 files are treated as absent. Later definitions
    of the same variable replace earlier ones, matching common .env file behavior.
    """
    try:
        content = (PROJECT_ROOT / ".env").read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return {}

    values: dict[str, str] = {}
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        exported = re.match(r"export\s+", line)
        if exported:
            line = line[exported.end() :]

        name, separator, raw_value = line.partition("=")
        name = name.strip()
        if name in PORT_VARIABLES:
            values[name] = _dotenv_value(raw_value) if separator else ""
    return values


def resolve_port(var: str, default: int, dotenv: dict[str, str]) -> tuple[int | None, str, str]:
    """Return (port, raw value, source); shell values take precedence over .env."""
    if var in os.environ:
        raw = os.environ[var]
        source = "shell"
    elif var in dotenv:
        raw = dotenv[var]
        source = ".env"
    else:
        return default, "", "default"

    # Compose's ${VAR:-default} uses the default when the selected value is empty.
    if raw == "":
        return default, "", "default"

    if not re.fullmatch(r"[0-9]+", raw):
        return None, raw, source

    try:
        port = int(raw)
    except ValueError:
        return None, raw, source

    if not 1 <= port <= 65535:
        return None, raw, source
    return port, raw, source


def _port_label(port: int, var: str, source: str) -> str:
    if source == "shell":
        return f"Port {port} ({var})"
    if source == ".env":
        return f"Port {port} ({var} from .env)"
    return f"Port {port}"


def _source_detail(var: str, source: str) -> str:
    return f"{var} ({source})"


def suggest_spare_port(port: int, reserved: set[int]) -> int | None:
    """Find a genuinely free port, avoiding every configured port.

    Search at most 100 candidates. Wrap around at 65535, and never invent a
    fallback when no candidate has actually passed the socket check.
    """
    for offset in range(80, 180):
        candidate = ((port + offset - 1) % 65535) + 1
        if candidate not in reserved and port_free(candidate):
            return candidate
    return None


def check_ports() -> list[Result]:
    """Resolve all configured ports before checking duplicates or socket availability."""
    dotenv = load_dotenv()
    settings: list[tuple[str, str, int | None, str, str]] = []

    for var, default, what in PORTS:
        port, raw, source = resolve_port(var, default, dotenv)
        settings.append((var, what, port, raw, source))

    by_port: dict[int, list[tuple[str, str]]] = {}
    for var, _, port, _, source in settings:
        if port is not None:
            by_port.setdefault(port, []).append((var, source))

    duplicates = {port: entries for port, entries in by_port.items() if len(entries) > 1}
    reserved = set(by_port)
    reported_duplicates: set[int] = set()
    results: list[Result] = []

    for var, what, port, raw, source in settings:
        if port is None:
            fix = (
                f"export {var}=<1-65535>"
                if source == "shell"
                else f"Set {var}=<1-65535> in the project .env file."
            )
            results.append(
                Result(
                    False,
                    f"{var}={raw!r} from {source} isn't a port number.",
                    fix,
                )
            )
            continue

        if port in duplicates:
            if port not in reported_duplicates:
                details = ", ".join(
                    _source_detail(name, origin) for name, origin in duplicates[port]
                )
                results.append(
                    Result(
                        False,
                        f"Port {port} is set twice: {details}.",
                        "Give one of these variables a different port in the shell or .env file.",
                    )
                )
                reported_duplicates.add(port)
            continue

        label = _port_label(port, var, source)
        if port_free(port):
            results.append(Result(True, f"{label} free for {what}"))
            continue

        spare = suggest_spare_port(port, reserved)
        if spare is None:
            fix = f"Free port {port}, or choose another valid port for {var}."
            results.append(Result(False, f"{label} is taken.", fix, True))
        else:
            results.append(
                Result(
                    False,
                    f"{label} is taken. Free it, or run:",
                    f"{var}={spare} make demo",
                    True,
                )
            )

    return results


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    results += check_ports()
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
        sys.stdout.reconfigure(
            encoding="utf-8"
        )  # Reconfigure UTF-8 so Windows consoles can display the status marks.
    results = checks()
    print(report(results))
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
