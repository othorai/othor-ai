# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes.
Standard library only and no network calls, so it runs before anything is installed.

A port override is read where Docker Compose reads it: from the shell, or else from the `.env`
file beside docker-compose.yml. The shell wins, as it does for Compose.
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
# Compose reads this file for the ${OTHOR_*_PORT:-default} values in docker-compose.yml
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
# the bind-mounted data folder: `make seed` writes the sample's Sheets fixtures under data/sample
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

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
    # WSL 1 names a fake 4.4.0 kernel ("4.4.0-19041-Microsoft"); anything else that says Microsoft
    # is WSL 2's real kernel ("...-microsoft-standard-WSL2", or a custom build). Not WSL_INTEROP:
    # recent WSL 1 sets it too (public PR #233)
    return "wsl1" if re.fullmatch(r"4\.4\.0-\d+-microsoft", release) else "wsl2"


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
    said = f"{text}\n{out.stderr if out else ''}".lower()
    if "permission denied" in said and "docker.sock" in said:
        return check_socket(kind)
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
            # not every Linux runs systemd (containers, minimal distros, a WSL distro with its own
            # engine) (#213)
            fix = (
                "Start Docker: Docker Desktop, or sudo systemctl start docker\n"
                "(without systemd: sudo service docker start)."
            )
        return Result(False, "Docker is installed but its daemon isn't answering.", fix)
    return Result(True, f"Docker {version_in(server.group(1))} · daemon answering")


def check_socket(kind: str) -> Result:
    """Docker answers, but not to this user: its socket refused us (othor-ai #222)."""
    if kind.startswith("wsl"):
        fix = (
            "Turn on WSL integration for this distribution in Docker Desktop\n"
            "(Settings › Resources › WSL integration), then close this terminal and open a new one."
        )
    else:
        fix = "sudo usermod -aG docker $USER\nthen log out and back in (or run: newgrp docker)."
    return Result(
        False, "Docker is installed, but this user may not use it (permission denied).", fix
    )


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
    """True when Docker could publish the port: binds all interfaces and loopback with
    SO_REUSEADDR (outside Windows), so a process listening only on 127.0.0.1 still counts
    as taken on macOS while a closing socket after `make down` does not."""
    for host in ("0.0.0.0", "127.0.0.1"):  # noqa: S104 - a bind test, closed at once
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if OS != "win32":  # on Windows SO_REUSEADDR would let the bind steal a port in use
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
            except OSError:
                return False
    return True


_ENV_LINE = re.compile(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*[=:]\s*(.*)")


def parse_env(text: str) -> dict[str, str]:
    """The NAME=value lines of a `.env` file, as Docker Compose reads them: `export` and quotes
    are dropped, ` # a comment` ends an unquoted value, and a later line wins."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        m = _ENV_LINE.fullmatch(line)
        if not m:
            continue  # a blank line or a comment
        name, value = m.group(1), m.group(2).strip()
        quote = value[:1]
        if quote in ("'", '"') and value.find(quote, 1) > 0:
            value = value[1 : value.find(quote, 1)]
        else:
            value = value.split(" #", 1)[0].rstrip()
        values[name] = value
    return values


def read_env_file() -> tuple[dict[str, str], Result | None]:
    """What the stack's `.env` sets, and the problem when it can't be read. No file is no
    problem: a fresh clone has none, and `make dev` copies .env.example, which sets no ports."""
    name = ENV_FILE.name
    if not ENV_FILE.is_file():
        return {}, None
    try:
        return parse_env(ENV_FILE.read_text(encoding="utf-8-sig")), None
    except OSError:
        return {}, Result(False, f"{name} can't be read.", f"chmod u+r {name}")
    except UnicodeDecodeError:
        return {}, Result(
            False,
            f"{name} isn't UTF-8 text, so Docker Compose can't read it.",
            "Save it again as UTF-8 (Windows PowerShell's `>` writes UTF-16).",
        )


def override(var: str, from_file: Mapping[str, str]) -> tuple[str, str]:
    """A port variable's value and where Compose takes it from: "shell", "file", or "shell over
    file" when the shell hides a different value in `.env`. The shell wins whenever it sets the
    variable, even to nothing. ("", "") means the default port."""
    filed = from_file.get(var, "")
    if var not in os.environ:
        return filed, "file" if filed else ""
    raw = os.environ[var].strip()
    if filed not in ("", raw):
        return raw, "shell over file"
    return raw, "shell" if raw else ""


# what a port's line says after "Port N", by where its override comes from
_FROM = {
    "": "",
    "shell": " ({var})",
    "file": " ({var} in {env})",
    "shell over file": " ({var} in your shell, which overrides {env})",
}


def port_value(raw: str, default: int) -> int | None:
    """The port an override asks for (the default when it is empty); None when it isn't a port.
    isascii: str.isdigit() takes '²' (int() then raises) and '８０００' (Compose refuses it)."""
    if not raw:
        return default

    if not raw.isascii() or not raw.isdigit():
        return None

    try:
        port = int(raw)
    except ValueError:
        return None

    return port if 1 <= port <= 65535 else None


def check_port(
    var: str,
    default: int,
    what: str,
    taken: set[int],
    from_file: Mapping[str, str],
    avoid: set[int] | None = None,
) -> Result:
    """`taken`: the ports checked so far. `avoid`: every port the stack will use or was offered,
    so a suggestion never lands on another variable's port or on another suggestion."""
    avoid = set(taken) if avoid is None else avoid
    raw, source = override(var, from_file)
    env, in_file = ENV_FILE.name, source == "file"
    port = port_value(raw, default)
    if port is None:
        if in_file:
            found = f"{var}={raw!r} in {env} isn't a port number."
            return Result(False, found, f"Set it in {env}: {var}=<1-65535>")
        return Result(False, f"{var}={raw!r} isn't a port number.", f"export {var}=<1-65535>")
    label = f"Port {port}" + _FROM[source].format(var=var, env=env)
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    spare = spare_port(port, avoid)
    if spare is None:
        fix = f"Free it, or change {var} in {env}." if in_file else f"Free it, or set {var}."
        return Result(False, f"{label} is taken, and no free port is near it.", fix, True)
    if in_file:
        found = f"{label} is taken. Free it, or change the line in {env}:"
        return Result(False, found, f"{var}={spare}", True)
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def spare_port(port: int, avoid: set[int]) -> int | None:
    """A port to offer instead, checked free and not one the stack uses or was already offered
    (added to `avoid`); None when the next hundred ports have none, rather than a guess."""
    near = range(port + 80, min(port + 180, 65536))
    spare = next((p for p in near if p not in avoid and port_free(p)), None)
    if spare is not None:
        avoid.add(spare)
    return spare


def check_data_dir() -> Result | None:
    """The sample paths must be writable directories if they already exist. Docker-created
    folders can be owned by root (othor-ai #222). None when neither path exists or on Windows."""
    if OS == "win32":
        return None
    for folder in (DATA_DIR, DATA_DIR / "sample"):
        name = folder.relative_to(DATA_DIR.parent).as_posix()
        if not folder.is_dir() and (folder.exists() or folder.is_symlink()):
            return Result(
                False,
                f"{name} exists but isn't a directory, so make dev can't create data/sample.",
                f"Move {name} aside, then run make doctor again.",
            )
        if folder.is_dir() and not os.access(folder, os.W_OK | os.X_OK):
            return Result(
                False,
                f"{name}/ isn't writable by you (Docker created it as root), so make seed will fail.",
                'sudo chown -R "$(id -u):$(id -g)" data',
            )
    if DATA_DIR.is_dir():
        return Result(True, "data/ writable for the sample data")
    return None


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    data = check_data_dir()
    if data:
        results.append(data)
    from_file, problem = read_env_file()
    if problem:
        results.append(problem)
    taken: set[int] = set()
    # every port the stack asks for, so no suggestion lands on one of them
    asked = (port_value(override(var, from_file)[0], default) for var, default, _ in PORTS)
    avoid = {p for p in asked if p is not None}
    results += [
        check_port(var, default, what, taken, from_file, avoid) for var, default, what in PORTS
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
