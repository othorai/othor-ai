# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes. Port
overrides resolve as Docker Compose does: the OS environment wins, then the `.env` file
Compose reads too, then the default.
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

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"

# (override variable, default host port, what listens there), as in docker-compose.yml
PORTS = (
    ("OTHOR_APP_PORT", 8000, "the app"),
    ("OTHOR_MAILPIT_PORT", 8026, "the test mailbox"),
    ("OTHOR_SMTP_PORT", 1026, "the test mailbox's SMTP"),
    ("OTHOR_META_DB_PORT", 5442, "the metadata Postgres"),
    ("OTHOR_SALES_DW_PORT", 5443, "the sample PostgreSQL"),
    ("OTHOR_ERP_DB_PORT", 3307, "the sample MySQL"),
)
PORT_VARS = frozenset(var for var, _, _ in PORTS)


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


def read_dotenv(path: Path) -> dict[str, tuple[str, bool]] | Result:
    """Port overrides from a .env file, parsed like Compose: blank lines and `#` comments
    skipped, optional `export` prefix, quotes (unclosed quotes fail with the line number),
    inline `#` comments after whitespace on unquoted values, and a UTF-8 BOM ignored. Only
    the six port names are kept, so secrets in the file are never stored or printed. A
    missing file gives {}; an unreadable or undecodable one fails without showing contents."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    except OSError:
        return Result(
            False,
            "Couldn't open .env.",
            "Check that .env is a readable file: ls -ld .env",
        )
    except UnicodeDecodeError:
        return Result(
            False,
            "Couldn't read .env as UTF-8.",
            "Save .env with UTF-8 encoding.",
        )
    values: dict[str, tuple[str, bool]] = {}
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^export[ \t]+", "", line)
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key not in PORT_VARS:
            continue
        if value[:1] in {'"', "'"}:
            quote = value[0]
            pattern = r'^"((?:\\.|[^"\\])*)"' if quote == '"' else r"^'((?:\\.|[^'\\])*)'"
            m = re.match(pattern, value)
            if not m:
                return Result(
                    False,
                    f"Line {lineno} of .env has an unclosed quote.",
                    "Close the quote in .env, or remove it.",
                )
            values[key] = (m.group(1), quote == '"')
        else:
            # `#` starts an inline comment only after whitespace, never at the start of a value
            values[key] = (re.split(r"[ \t]+#", value, maxsplit=1)[0].rstrip(), True)
    return values


def valid_port(raw: str) -> int | None:
    """Parse an ASCII port number in 1..65535 without risking int() on huge digit strings."""
    if not (raw.isascii() and raw.isdigit()):
        return None
    trimmed = raw.lstrip("0")
    if not trimmed or len(trimmed) > 5:
        return None
    port = int(trimmed)
    return port if 1 <= port <= 65535 else None


# Compose's order for `${VAR:-default}`: the OS environment (which wins even when empty),
# then .env, then the default. Shell values aren't stripped because Compose rejects spaces.
def port_setting(var: str, dotenv: dict[str, tuple[str, bool]]) -> tuple[str, str, bool]:
    if var in os.environ:
        return os.environ[var], "the environment", False
    if var in dotenv:
        value, can_interpolate = dotenv[var]
        return value, ".env", can_interpolate
    return "", "", False


def check_port(
    var: str, default: int, what: str, taken: set[int], dotenv: dict[str, tuple[str, bool]]
) -> Result:
    raw, source, can_interpolate = port_setting(var, dotenv)
    if raw and can_interpolate and "$" in raw:
        # Compose interpolates `${OTHER:-9}`; doctor doesn't, so it says so instead of guessing
        return Result(
            False,
            f"{var}={raw!r} in .env uses $, which make doctor can't work out.",
            "Set a plain port number in .env.",
        )
    if raw:
        parsed = valid_port(raw)
        if parsed is None:
            if source == ".env":
                return Result(
                    False,
                    f"{var}={raw!r} in .env isn't a port number.",
                    f"Set {var}=<1-65535> in .env, or delete that line.",
                )
            return Result(False, f"{var}={raw!r} isn't a port number.", f"export {var}=<1-65535>")
        port = parsed
    else:
        port = default
    label = f"Port {port}"
    if raw:
        label += f" ({var} in .env)" if source == ".env" else f" ({var})"
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    candidates = (
        range(port + 80, min(port + 180, 65536)) if port + 80 <= 65535 else range(8080, 8180)
    )
    spare = next((p for p in candidates if port_free(p)), candidates.start)
    # the shell override, not .env: `othor seed` reads these ports from the shell only
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    taken: set[int] = set()
    dotenv = read_dotenv(ENV_FILE)
    if isinstance(dotenv, Result):
        results.append(dotenv)
        dotenv = {}
    results += [check_port(var, default, what, taken, dotenv) for var, default, what in PORTS]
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
