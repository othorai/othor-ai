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
# Ports `make seed` reads from the shell alone; Compose also reads them from .env.
SEED_READS_SHELL_ONLY = ("OTHOR_ERP_DB_PORT", "OTHOR_SALES_DW_PORT")


# The .env Docker Compose reads: the one next to docker-compose.yml, wherever doctor runs from.
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

# Consume a whole quoted value, even for unrelated settings, so text inside it cannot
# masquerade as a port assignment.
_QUOTED = r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""
_DOTENV_ASSIGNMENT = re.compile(
    rf"^[ \t]*(?:export[ \t]+)?(?P<name>[A-Za-z_][\w.]*)[ \t]*[=:]"
    rf"(?:[ \t]*(?P<quoted>{_QUOTED})[ \t]*(?:\#[^\n]*)?|(?P<plain>[^\n]*))$",
    re.MULTILINE,
)
# $$, $NAME, ${NAME}, and ${NAME} with :-default, -default, :+alt, +alt, :?error, ?error
_REFERENCE = re.compile(
    r"\$(?:(?P<dollar>\$)|(?P<plain>[A-Za-z_]\w*)"
    r"|\{(?P<name>[A-Za-z_]\w*)(?:(?P<op>:?[-+?])(?P<arg>[^}]*))?\})"
)


def expand(value: str, earlier: dict[str, str]) -> str:
    """Interpolate a .env value as Compose does: from the shell first, then earlier lines."""

    def sub(m: re.Match[str]) -> str:
        if m["dollar"]:
            return "$"
        name, op, arg = m["plain"] or m["name"], m["op"] or "", m["arg"]
        found = os.environ.get(name, earlier.get(name))
        is_set = found is not None and (found != "" or not op.startswith(":"))
        if op.endswith("-"):
            return (found or "") if is_set else arg
        if op.endswith("+"):
            return arg if is_set else ""
        if op.endswith("?") and not is_set:
            return m[0]  # Compose refuses to start; left as is, it fails the port check
        return found or ""

    return _REFERENCE.sub(sub, value)


def read_port_overrides(path: Path) -> dict[str, str]:
    """The port settings in .env, interpolated as Compose would, or {} when there's no .env."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return {}
    keys = {var for var, _, _ in PORTS}
    earlier: dict[str, str] = {}
    for match in _DOTENV_ASSIGNMENT.finditer(text):
        quoted, plain = match["quoted"], match["plain"]
        if quoted is not None and quoted.startswith("'"):
            value = quoted[1:-1]  # single quotes: taken literally, no ${...}
        elif quoted is not None:
            value = expand(quoted[1:-1], earlier)
        else:
            # Compose starts an inline comment at " #" (a space, then a hash), nowhere else.
            value = expand(plain.split(" #", 1)[0].strip(" \t"), earlier)
        earlier[match["name"]] = value
    return {name: value for name, value in earlier.items() if name in keys}


def port_number(raw: str, default: int) -> int | None:
    if not raw:
        return default
    digits = raw.lstrip("0")
    if digits.isascii() and digits.isdecimal() and len(digits) <= 5:
        port = int(digits)
        if port <= 65535:
            return port
    return None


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


def check_port(
    var: str, port: int | None, what: str, source: str, taken: set[int], configured: set[int]
) -> Result:
    """source is "" for the default, "shell" or ".env": where the setting came from."""
    if port is None:
        if source == ".env":
            fix = f"Set {var}=<1-65535> in .env, or remove that line to use the default."
            return Result(False, f"{var} in .env isn't a port number.", fix)
        fix = f"Set {var} to a port from 1 to 65535, or run: unset {var}"
        return Result(False, f"{var} in your shell environment isn't a port number.", fix)
    label = f"Port {port}" + {"": "", "shell": f" ({var})", ".env": f" ({var} from .env)"}[source]
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    nearby = (p for p in range(port + 80, min(port + 180, 65536)) if p not in configured)
    spare = next((p for p in nearby if port_free(p)), None)
    if spare is None:
        fix = f"Free port {port}, or set {var} to an unused port and run make doctor again."
        return Result(False, f"{label} is taken.", fix, True)
    # The shell form works for every step of make demo; a .env-only value doesn't reach seed.
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def check_seed_sees(var: str, port: int) -> Result:
    """`make seed` runs on this machine and reads these ports from the shell only, not from
    .env (othor/cli.py), so a port moved only in .env sends it to the old one mid-demo."""
    return Result(
        False,
        f"{var}={port} is in .env, but make seed reads it only from your shell. Run:",
        f"export {var}={port}",
    )


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    try:
        overrides = read_port_overrides(ENV_FILE)
    except (OSError, UnicodeError):
        results.append(
            Result(
                False,
                "Couldn't read .env; host ports were not checked.",
                "Make .env a readable UTF-8 file and run make doctor again.",
            )
        )
        return results
    # Compose's order: the shell wins, even when set to "", then .env, then the default.
    source = {
        var: "shell" if var in os.environ else ".env" if var in overrides else ""
        for var, _, _ in PORTS
    }
    raw = {var: os.environ.get(var, overrides.get(var, "")) for var, _, _ in PORTS}
    ports = {var: port_number(raw[var], default) for var, default, _ in PORTS}
    configured = {port for port in ports.values() if port is not None}
    taken: set[int] = set()
    for var, default, what in PORTS:
        src = source[var] if raw[var] else ""  # an empty value means the default
        results.append(check_port(var, ports[var], what, src, taken, configured))
        port = ports[var]
        if var in SEED_READS_SHELL_ONLY and src == ".env" and port not in (None, default):
            results.append(check_seed_sees(var, port))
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
