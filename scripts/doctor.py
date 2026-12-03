# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports, moved as Docker
Compose would move them by OTHOR_*_PORT in the shell or in .env) and prints one line per
check. Every failed check says how to fix it. Exits 0 when everything passes.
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
# beside docker-compose.yml, where Compose reads it
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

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


# One `KEY=value` of a .env file, by Docker Compose's rules: `export ` and YAML-style `KEY: value`
# are allowed; a quoted value may span lines, so a line inside one is never read as a variable.
DOTENV_LINE = re.compile(
    r"""^[ \t]*(?:export[ \t]+)?(?P<key>[\w.\[\]-]+)[ \t]*[=:][ \t]*"""
    r"""(?:(?P<q>["'])(?P<quoted>(?:\\.|(?!(?P=q))[^\\])*)(?P=q)|(?P<plain>[^\n]*))""",
    re.MULTILINE,
)


def read_dotenv(path: Path) -> dict[str, str]:
    """The variables Docker Compose takes from .env: quotes removed, ` #` starting a comment in an
    unquoted value, the last line winning. `${VAR}` in a value is left as it is. A missing or
    unreadable file has none."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")  # -sig: Notepad's BOM
    except OSError:
        return {}
    found: dict[str, str] = {}
    for m in DOTENV_LINE.finditer(text):
        if m["q"]:
            found[m["key"]] = re.sub(r"\\(.)", r"\1", m["quoted"])
        else:
            found[m["key"]] = m["plain"].split(" #", 1)[0].rstrip()
    return found


def check_port(
    var: str,
    default: int,
    what: str,
    taken: dict[int, tuple[str, bool]],  # port -> (the variable that has it, set in .env?)
    dotenv: Mapping[str, str],
) -> Result:
    # Compose takes a variable that is set in the shell, even to nothing, over .env
    in_shell = var in os.environ
    raw = (os.environ[var] if in_shell else dotenv.get(var, "")).strip()
    in_dotenv = bool(raw) and not in_shell
    if raw and not (raw.isdigit() and 1 <= int(raw) <= 65535):
        if in_dotenv:
            return Result(
                False,
                f"{var}={raw!r} in .env isn't a port number.",
                f"In .env, set {var}=<1-65535> or delete that line.",
            )
        return Result(False, f"{var}={raw!r} isn't a port number.", f"export {var}=<1-65535>")
    port = int(raw) if raw else default  # empty is the default, as `${VAR:-default}` makes it
    hidden = dotenv.get(var, "").strip() if in_shell else ""
    if hidden and hidden != raw:
        label = f"Port {port} ({var} from your shell, not .env's {hidden})"
    elif in_dotenv:
        label = f"Port {port} ({var} from .env)"
    else:
        label = f"Port {port}" + (f" ({var})" if raw else "")
    if port in taken:
        first, first_in_dotenv = taken[port]
        # the fix moves whichever of the two was overridden, never a default nobody set
        move, move_in_dotenv = (var, in_dotenv) if raw else (first, first_in_dotenv)
        fix = (
            f"{'In .env, give' if move_in_dotenv else 'Give'} {move} a port no other variable uses."
        )
        return Result(False, f"{label} is set twice: {first} uses it too.", fix)
    taken[port] = (var, in_dotenv)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    spare = next((p for p in range(port + 80, port + 180) if port_free(p)), port + 80)
    if in_dotenv:
        return Result(
            False, f"{label} is taken. Free it, or change it in .env:", f"{var}={spare}", True
        )
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    taken: dict[int, tuple[str, bool]] = {}
    dotenv = read_dotenv(ENV_FILE)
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
