# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes.
Standard library only and no network calls, so it runs before anything is installed.

Port overrides come from the shell, then from `.env` beside this repo's docker-compose.yml.
That is the same order Docker Compose uses, so a port set only in `.env` is the one we test.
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


@dataclass(frozen=True)
class Dotenv:
    values: dict[str, str]  # the six port variables; nothing else from .env is kept
    error: str = ""


_ENV_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PORT_VARS = {var for var, _, _ in PORTS}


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


def dotenv_path() -> Path:
    """The file Docker Compose reads when `make demo` is run from the repo root."""
    return Path(__file__).resolve().parent.parent / ".env"


def parse_env(text: str) -> dict[str, str]:
    """KEY=VALUE lines the way Compose's `.env` file does: comments, `export`, quotes.

    A later line wins. Inline comments count only on unquoted values, and only when a
    space separates them, matching the style of `.env.example`.
    """
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, sep, rest = line.partition("=")
        key = key.strip()
        if not sep or not _ENV_KEY.fullmatch(key):
            continue
        values[key] = _env_value(rest.strip())
    return values


def _env_value(raw: str) -> str:
    # `"" in "'"` is True in Python, so an empty `KEY=` must not be treated as a quote.
    if raw and raw[0] in "\"'":
        quote = raw[0]
        end = raw.find(quote, 1)
        if end != -1:
            return raw[1:end]
    comment = re.search(r"\s+#", raw)
    if comment:
        raw = raw[: comment.start()]
    return raw.strip()


def read_dotenv() -> Dotenv:
    path = dotenv_path()
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return Dotenv({})
    except UnicodeError:
        return Dotenv({}, f"{path.name} isn't UTF-8, so its port overrides were skipped.")
    except OSError:
        return Dotenv(
            {}, f"{path.name} is there but couldn't be read, so its port overrides were skipped."
        )
    parsed = parse_env(text)
    return Dotenv({key: parsed[key] for key in _PORT_VARS if key in parsed})


def port_setting(
    var: str, environ: Mapping[str, str], file_values: Mapping[str, str]
) -> tuple[str, bool]:
    """The raw override and whether it came from `.env`.

    A variable set in the shell, even to an empty string, hides `.env`. Compose then
    applies `${VAR:-default}`, so an empty value means the default port.
    """
    if var in environ:
        return environ[var].strip(), False
    if var in file_values:
        return file_values[var].strip(), True
    return "", False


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
    var: str, default: int, what: str, taken: set[int], raw: str, from_file: bool
) -> Result:
    if raw and not (raw.isdigit() and 1 <= int(raw) <= 65535):
        found = f"{var}={raw!r} isn't a port number."
        fix = f"export {var}=<1-65535>"
        if from_file:
            found = f"{var}={raw!r} in .env isn't a port number."
            fix = f"Set {var} in .env to a number from 1 to 65535, or run:\nexport {var}=<1-65535>"
        return Result(False, found, fix)
    port = int(raw) if raw else default
    where = f" ({var} from .env)" if raw and from_file else (f" ({var})" if raw else "")
    label = f"Port {port}{where}"
    if port in taken:
        fix = f"Give {var} a port no other variable uses."
        if from_file:
            fix = f"Change {var} in .env to a port no other variable uses."
        return Result(False, f"{label} is set twice.", fix)
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    spare = next((p for p in range(port + 80, port + 180) if port_free(p)), port + 80)
    fix = f"{var}={spare} make demo"
    if from_file:
        fix = (
            f"{var}={spare} make demo\n"
            f"or set {var}={spare} in .env (Docker Compose reads that file too)."
        )
    return Result(False, f"{label} is taken. Free it, or run:", fix, True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    dotenv = read_dotenv()
    if dotenv.error:
        results.append(
            Result(
                False,
                dotenv.error,
                "Save .env as UTF-8 in the project directory, next to docker-compose.yml.",
            )
        )
    taken: set[int] = set()
    for var, default, what in PORTS:
        raw, from_file = port_setting(var, os.environ, dotenv.values)
        results.append(check_port(var, default, what, taken, raw, from_file))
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
