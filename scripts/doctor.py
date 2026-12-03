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


# Files Compose may prefer to, or merge with, the bundled docker-compose.yml.
AUTO_COMPOSE_FILES = (
    "compose.yaml",
    "compose.yml",
    "compose.override.yaml",
    "compose.override.yml",
    "docker-compose.override.yaml",
    "docker-compose.override.yml",
)

DOTENV_ENTRY = re.compile(r"(?:export[ \t]+)?([\w.\[\]-]+)[ \t]*(?:[:=](.*))?")
# Match the same closing quote, consuming escaped characters in pairs.
DOTENV_QUOTED = {
    quote: re.compile(rf"{quote}((?:\\.|[^{quote}\\])*){quote}", re.DOTALL) for quote in ("'", '"')
}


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


def read_dotenv(path: Path) -> dict[str, tuple[str, bool]]:
    """Read port and Compose file settings, flagging values that require expansion."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}

    names = {var for var, _, _ in PORTS} | {"COMPOSE_FILE", "COMPOSE_DISABLE_ENV_FILE"}
    values: dict[str, tuple[str, bool]] = {}
    offset = quoted_end = 0
    for number, line in enumerate(text.split("\n"), 1):
        start, line_end = offset, offset + len(line)
        offset = line_end + 1
        if start < quoted_end:  # a continuation of a quoted value, possibly an unrelated secret
            continue
        line = line.lstrip()
        if not line or line.startswith("#"):
            continue
        entry = DOTENV_ENTRY.fullmatch(line)
        if entry is None:
            raise ValueError(f".env line {number} has an invalid variable assignment.")
        name, value = entry.groups()
        if value is None:  # a bare name inherits from the process or leaves the file value alone
            continue

        raw = value.lstrip()
        quote = raw[:1]
        if quote in DOTENV_QUOTED:
            quoted = DOTENV_QUOTED[quote].match(text, line_end - len(raw))
            if quoted is None:
                raise ValueError(f".env line {number} has an unterminated quoted value.")
            quoted_end = quoted.end()
            end = text.find("\n", quoted_end)
            suffix = text[quoted_end : len(text) if end == -1 else end].lstrip()
            if suffix and not suffix.startswith("#"):
                raise ValueError(f".env line {number} has unexpected text after a quoted value.")
            raw = quoted[1]
            needs_expansion = quote == '"' and ("$" in raw or "\\" in raw)
        else:
            raw = raw.partition(" #")[0].rstrip()
            needs_expansion = "$" in raw
        if name in names:
            values[name] = (raw, needs_expansion)
    return values


def resolve_port(var: str, default: int, file_value: tuple[str, bool]) -> tuple[int, str] | Result:
    """Resolve the effective port and its diagnostic label, or report an invalid setting."""
    raw = os.environ.get(var)
    if raw is None:
        raw, needs_expansion = file_value
        fix = f"Set {var} to a literal port number from 1 to 65535 in .env."
        if needs_expansion:
            return Result(False, f"{var} in .env uses interpolation or escapes.", fix)
    else:
        fix = f"export {var}={default}"

    port = default
    if raw:  # Compose's ${VAR:-default} also uses the default for an explicitly empty value.
        digits = raw.removeprefix("+").lstrip("0")
        port = int(digits) if re.fullmatch(r"[0-9]{1,5}", digits) else 0
        if not 1 <= port <= 65535:
            return Result(False, f"{var} isn't a port number.", fix)
    label = f"Port {port}" + (f" ({var})" if raw else "")
    return port, label


def check_port(
    var: str, what: str, resolved: tuple[int, str], taken: set[int], configured: set[int]
) -> Result:
    port, label = resolved
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    start = port + 80 if port + 179 <= 65535 else port - 179
    spare = next(
        (p for p in range(start, start + 100) if p not in configured and port_free(p)), None
    )
    if spare is None:
        return Result(False, f"{label} is taken.", f"Free it or give {var} a free port.", True)
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    # The Makefile runs doctor and the development Compose file from the same directory.
    try:
        overrides = read_dotenv(Path(".env"))
    except (OSError, UnicodeError):
        result = Result(False, "Cannot read .env.", "Check its permissions and UTF-8 encoding.")
        return [*results, result]
    except ValueError as error:
        result = Result(False, str(error), "Fix the indicated line in .env and rerun make doctor.")
        return [*results, result]

    compose_file = os.environ.get("COMPOSE_FILE", overrides.get("COMPOSE_FILE", ("", False))[0])
    disable_env = os.environ.get(
        "COMPOSE_DISABLE_ENV_FILE", overrides.get("COMPOSE_DISABLE_ENV_FILE", ("", False))[0]
    )
    if (
        compose_file not in ("", "docker-compose.yml", "./docker-compose.yml")
        or os.environ.get("COMPOSE_ENV_FILES")
        or disable_env not in ("", "0", "false", "False", "FALSE")
    ):
        return [
            *results,
            Result(
                False,
                "Custom Compose file or .env selection is unsupported by make doctor.",
                "Use the repository's default Compose file and .env selection, or check the "
                "published ports with docker compose config.",
            ),
        ]

    if not compose_file:
        discovered = next((name for name in AUTO_COMPOSE_FILES if Path(name).is_file()), None)
        if discovered:
            result = Result(
                False,
                f"Compose automatically discovers {discovered}.",
                "To check the bundled setup, run COMPOSE_FILE=docker-compose.yml make doctor.",
            )
            return [*results, result]

    resolved = {
        var: resolve_port(var, default, overrides.get(var, ("", False)))
        for var, default, _ in PORTS
    }
    configured = {port[0] for port in resolved.values() if not isinstance(port, Result)}
    taken: set[int] = set()
    for var, _, what in PORTS:
        port = resolved[var]
        results.append(
            port if isinstance(port, Result) else check_port(var, what, port, taken, configured)
        )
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
