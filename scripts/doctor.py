# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes.
Port overrides come from the shell, then from .env, as in Docker Compose.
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
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"  # beside docker-compose.yml

# (override variable, default host port, what listens there), as in docker-compose.yml
PORTS = (
    ("OTHOR_APP_PORT", 8000, "the app"),
    ("OTHOR_MAILPIT_PORT", 8026, "the test mailbox"),
    ("OTHOR_SMTP_PORT", 1026, "the test mailbox's SMTP"),
    ("OTHOR_META_DB_PORT", 5442, "the metadata Postgres"),
    ("OTHOR_SALES_DW_PORT", 5443, "the sample PostgreSQL"),
    ("OTHOR_ERP_DB_PORT", 3307, "the sample MySQL"),
)

# .env as Compose reads it (compose-go's dotenv parser): blanks and comments, then one entry.
# A quoted value can span lines, so the file can't be read line by line.
SKIP = re.compile(r"(?:\s|#[^\n]*)*")
ENTRY = re.compile(
    r"""
    (?:export[^\S\n]+)? (?!export\s) (?P<key>[\w.\-\[\]]+) [^\S\n]*
    (?:
        [=:] [^\S\n]*
        (?: "(?P<double>(?:\\.|[^"\\])*)"
          | '(?P<single>(?:\\.|[^'\\])*)'
          | (?P<plain>(?:[^\s"'][^\n]*)?) (?=\n|\Z)  # a quote that never closes is an error
        )
      | (?=\n|\Z)  # a name on its own: passed through from the shell
    )
    """,
    re.VERBOSE | re.DOTALL,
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


class DotenvError(Exception):
    """Compose would refuse .env. Holds the line number only: .env can hold secrets."""

    def __init__(self, line: int) -> None:
        super().__init__(f"line {line}")
        self.line = line


def parse_dotenv(data: bytes) -> dict[str, str]:
    """The variables .env sets; the last one wins. `$VAR` and escapes are left as written."""
    text = data.decode("utf-8-sig", errors="replace")  # any byte may be in a value or a comment
    values: dict[str, str] = {}
    pos = 0
    while True:
        skipped = SKIP.match(text, pos)
        pos = skipped.end() if skipped else pos
        if pos == len(text):
            return values
        entry = ENTRY.match(text, pos)
        if entry is None:
            raise DotenvError(text.count("\n", 0, pos) + 1)
        pos = entry.end()
        key, double, single, plain = entry.group("key", "double", "single", "plain")
        if plain is not None:
            values[key] = plain.split(" #", 1)[0].rstrip()  # only a space starts a comment
        elif double is not None or single is not None:
            values[key] = double if double is not None else single


def read_dotenv() -> dict[str, str] | Result:
    """The variables in .env (none without one), or the problem that stops Compose reading it."""
    try:
        return parse_dotenv(ENV_FILE.read_bytes())
    except FileNotFoundError:
        return {}
    except OSError:
        return Result(
            False, ".env can't be opened.", "Check that it's a file you can read: ls -ld .env"
        )
    except DotenvError as e:
        return Result(
            False,
            f"Docker Compose can't read line {e.line} of .env.",
            "Write it as NAME=value, close any quotes, and save the file as UTF-8.",
        )


def check_port(
    var: str, default: int, what: str, taken: set[int], dotenv: Mapping[str, str]
) -> Result:
    in_file = var not in os.environ and var in dotenv  # the shell wins, even when it's empty
    raw = dotenv[var] if in_file else os.environ.get(var, "")
    where = " in .env" if in_file else ""
    if in_file and "$" in raw:
        return Result(
            False,
            f"{var} in .env uses $, which make doctor can't work out.",
            f"Use the number itself in .env: {var}=<1-65535>",
        )
    # isdigit() alone also passes characters such as ², which int() and Compose refuse
    if raw and not (raw.isascii() and raw.isdigit() and 1 <= int(raw) <= 65535):
        fix = f"{var}=<1-65535>"
        return Result(
            False,
            f"{var}={raw!r}{where} isn't a port number.",
            f"Set it in .env: {fix}" if in_file else f"export {fix}",
        )
    port = int(raw) if raw else default
    label = f"Port {port}" + (f" ({var}{where})" if raw else "")
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    spare = next((p for p in range(port + 80, port + 180) if port_free(p)), port + 80)
    # The same fix for a port from .env: the shell wins, and `othor seed` reads only the shell
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    dotenv = read_dotenv()
    if isinstance(dotenv, Result):
        return [*results, dotenv]  # which ports Compose would use isn't known
    taken: set[int] = set()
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
