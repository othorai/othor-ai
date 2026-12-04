# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes.
Standard library only and no network calls, so it runs before anything is installed.
Port overrides come from the shell, then the project .env, then the default. .env values must be
literal numbers or empty: `${...}` isn't expanded, and a Compose `--env-file` isn't followed.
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


def port_free(port: int) -> bool | None:
    """True when the port is free, False when it's taken, None when the bind was refused and
    neither can be established. Binds all interfaces with SO_REUSEADDR, as Docker does, so a
    socket still closing after `make down` doesn't count as taken."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if OS != "win32":  # on Windows SO_REUSEADDR would let the bind steal a port in use
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))  # noqa: S104 - a bind test, closed at once
        except PermissionError:
            return None
        except OSError:
            return False
    return True


def read_port_overrides(path: Path) -> dict[str, str]:
    """The port settings in the project .env, read as literal values: no interpolation."""
    try:
        contents = path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError) as exc:
        raise ValueError("Make sure .env is readable and saved as UTF-8.") from exc

    port_vars = {var for var, _, _ in PORTS}
    overrides: dict[str, str] = {}
    lines = iter(enumerate(contents.split("\n"), 1))
    for number, line in lines:
        rest = line.lstrip()
        while rest and not rest.startswith("#"):
            assignment = re.fullmatch(r"(?:export[ \t]+)?([\w.\[\]-]+)\s*(?:[=:]\s*(.*))?", rest)
            if assignment is None:
                raise ValueError(f"Use NAME=value in .env on line {number}.")
            var, value = assignment.groups()
            rest = ""
            if value is None:  # A bare key can only inherit an already-exported value.
                break
            if value.startswith(("'", '"')):
                quote = value[0]
                closing_quote = re.compile(rf"(?:\\.|[^\\{quote}])*{quote}(.*)")
                end = closing_quote.match(value, 1)
                if end is None:
                    # Skip continuation lines before looking for another key.
                    for _, continuation in lines:
                        if end := closing_quote.match(continuation):
                            break
                    else:
                        raise ValueError(f"Close the quoted value starting on .env line {number}.")
                else:
                    value = value[1 : end.start(1) - 1]
                rest = end[1].lstrip()  # Compose takes another assignment after a quoted value.
            else:
                value = value.partition(" #")[0].rstrip()
            if var in port_vars:
                overrides[var] = value
    return overrides


def resolve_port(raw: str, default: int) -> int | None:
    """Resolve an empty setting or validate a decimal TCP port."""
    if not raw:
        return default
    digits = raw.lstrip("0")
    if not re.fullmatch(r"[0-9]{1,5}", digits):
        return None
    port = int(digits)
    return port if port <= 65535 else None


def check_port(
    var: str, port: int, what: str, source: str, seen: dict[int, str], reserved: set[int]
) -> Result:
    setting = f"{var} in {source}" if source else var
    label = f"Port {port} ({setting})" if source else f"Port {port}"
    if port in seen:
        return Result(
            False,
            f"{label} is set twice (also used by {seen[port]}).",
            f"Give {setting} an unused port.",
        )
    seen[port] = setting
    free = port_free(port)
    if free is None:  # EACCES: free or taken, we can't tell, so the check hasn't passed
        return Result(
            False,
            f"{label} couldn't be checked: this user may not bind it.",
            f"Give {setting} a port this user can bind.",
        )
    if free:
        return Result(True, f"{label} free for {what}")
    start = max(1024, min(port + 80, 65536 - 100))
    spare = next(
        (p for p in range(start, start + 100) if p not in reserved and port_free(p) is True), None
    )
    if spare is None:
        return Result(
            False, f"{label} is taken.", f"Free it, or give {setting} an unused port.", True
        )
    reserved.add(spare)
    if source == ".env":
        return Result(False, f"{label} is taken.", f"Free it, or set {var}={spare} in .env.", True)
    command = f"export {var}={spare}" if source else f"{var}={spare} make demo"
    return Result(False, f"{label} is taken. Free it, or run:", command, True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))

    try:
        overrides = read_port_overrides(Path(__file__).resolve().parents[1] / ".env")
    except ValueError as exc:
        results.append(
            Result(False, "Couldn't read .env, so the six port checks were skipped.", str(exc))
        )
        return results

    # An empty shell variable masks .env, then Compose's `:-` uses the default.
    settings = {}
    for var, default, _ in PORTS:
        shell = os.environ.get(var)
        raw, source = (
            (shell, "the shell") if shell is not None else (overrides.get(var, ""), ".env")
        )
        settings[var] = resolve_port(raw, default), source if raw else ""
    reserved = {port for port, _ in settings.values() if port is not None}
    seen: dict[int, str] = {}
    for var, _, what in PORTS:
        port, source = settings[var]
        if port is None:
            fix = (
                f"Run `unset {var}` to use .env or the default, or export a port from 1 to 65535."
                if source == "the shell"
                else f"Set {var} in .env to a literal port from 1 to 65535, or leave it empty."
            )
            results.append(Result(False, f"{var} in {source} isn't a port number.", fix))
        else:
            results.append(check_port(var, port, what, source, seen, reserved))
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
