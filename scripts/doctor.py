# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes.
Standard library only and no network calls, so it runs before anything is installed.

Reads .env from the current directory (run from the repository root, or use make -C).
Supports single-line KEY=value / KEY: value, optional export, literal quotes and comments.
Shell values take precedence, including empty values, which select the default port.
Variable expansion, escape decoding, multiline values and alternate env files are not
supported. This is a literal-port reader, not a complete Compose configuration parser.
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


def env_value(value: str) -> str:
    """Read a single-line value without expanding variables or decoding escapes."""
    if value.startswith(("'", '"')):
        quote = value[0]
        escaped = False
        for i in range(1, len(value)):
            char = value[i]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                tail = value[i + 1 :].lstrip()
                if tail and not tail.startswith("#"):
                    raise ValueError("unexpected text after a quoted value")
                return value[1:i]
        raise ValueError("unclosed quote or unsupported multiline value")
    value = re.split(r"[ \t]+#", value, maxsplit=1)[0].rstrip()
    if value.endswith("\\"):
        raise ValueError("line continuations are not supported")
    return value


def read_port_overrides(path: Path) -> dict[str, str]:
    """Read once; validate line structure even for unrelated keys, then discard them."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    ports = {var for var, _, _ in PORTS}
    values: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        assignment = re.fullmatch(
            r"(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*[=:][ \t]*(.*)", line
        )
        if not assignment:
            raise ValueError(f".env line {number}: expected a single-line KEY=value assignment")
        key, value = assignment.groups()
        try:
            value = env_value(value)
        except ValueError as exc:
            raise ValueError(f".env line {number}: {exc}") from None
        if key in ports:
            values[key] = value  # Last assignment wins; validate ports after shell overrides.
    return values


def port_number(raw: str, default: int) -> int:
    """Resolve a selected value; zero marks an invalid port without exposing its contents."""
    try:
        if not raw:
            port = default
        elif raw.isascii() and raw.isdecimal():
            port = int(raw)
        else:
            port = 0
    except ValueError:  # Python also rejects excessively long integer strings.
        port = 0
    return port if 1 <= port <= 65535 else 0


def check_port(
    var: str, default: int, what: str, taken: set[int], raw: str, configured: set[int]
) -> Result:
    port = port_number(raw, default)
    if not port:
        return Result(
            False,
            f"{var} isn't a port number.",
            f"Set {var} to a literal decimal number from 1 to 65535 in .env or the shell.\n"
            "Doctor does not expand variables or decode escapes in port values.",
        )
    label = f"Port {port}" + (f" ({var})" if raw else "")
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    spare = next(
        (
            p
            for p in range(port + 80, min(port + 180, 65536))
            if p not in configured and port_free(p)
        ),
        None,
    )
    if spare is None:
        return Result(
            False,
            f"{label} is taken; no free spare found in the suggested range.",
            f"Free port {port}, or set {var} to another unused port from 1 to 65535 and rerun make doctor.",
            True,
        )
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    try:
        values = read_port_overrides(Path(".env"))
    except (OSError, UnicodeError):
        results.append(
            Result(
                False,
                "Cannot read .env.",
                "Check that .env is a readable UTF-8 file, then rerun make doctor.",
            )
        )
        return results
    except ValueError as exc:
        results.append(
            Result(
                False,
                str(exc),
                "Doctor supports single-line literal assignments only.\n"
                "Rewrite this .env entry without multiline/advanced syntax, then rerun make doctor.",
            )
        )
        return results
    for var, _, _ in PORTS:
        if var in os.environ:  # An explicitly empty shell value masks the file value.
            values[var] = os.environ[var].strip()
    # Reserve later services too, even if their ports are currently free on the host.
    configured = {port_number(values.get(var, ""), default) for var, default, _ in PORTS}
    taken: set[int] = set()
    results += [
        check_port(var, default, what, taken, values.get(var, ""), configured)
        for var, default, what in PORTS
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
