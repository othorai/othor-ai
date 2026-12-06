# SPDX-License-Identifier: Apache-2.0
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports, reading
OTHOR_*_PORT overrides from `.env` and the environment as Docker Compose does) and
prints one line per check. Every failed check says how to fix it. Exits 0 when
everything passes. Standard library only and no network calls, so it runs before
anything is installed.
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
ENV_FILE = Path(".env")

_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_UNQUOTED_COMMENT_RE = re.compile(r"\s+#")
_ENV_VAR_RE = re.compile(
    r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}|([A-Za-z_][A-Za-z0-9_]*))"
)
_DQ_TOKEN_RE = re.compile(
    r"\\(.)|\$(?:\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}|([A-Za-z_][A-Za-z0-9_]*))"
)
_DQ_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "$": "$"}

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


def _lookup_var(name: str, default: str, env: Mapping[str, str], environ: Mapping[str, str]) -> str:
    val = environ[name] if name in environ else env.get(name, "")
    return val if val else default


def _expand_vars(text: str, env: Mapping[str, str], environ: Mapping[str, str]) -> str:
    return _ENV_VAR_RE.sub(
        lambda m: _lookup_var(m.group(1) or m.group(3), m.group(2) or "", env, environ),
        text,
    )


def _parse_single_quoted(raw_val: str) -> tuple[str, bool]:
    end = raw_val.find("'", 1)
    if end == -1:
        return raw_val.strip(), False
    rest = raw_val[end + 1 :].strip()
    if rest and not rest.startswith("#"):
        return raw_val.strip(), False
    return raw_val[1:end], True


def _parse_double_quoted(
    raw_val: str, env: Mapping[str, str], environ: Mapping[str, str]
) -> tuple[str, bool]:
    i = 1
    while i < len(raw_val):
        if raw_val[i] == "\\":
            i += 2
            continue
        if raw_val[i] == '"':
            break
        i += 1
    else:
        return raw_val.strip(), False

    rest = raw_val[i + 1 :].strip()
    if rest and not rest.startswith("#"):
        return raw_val.strip(), False

    def _replace(m: re.Match[str]) -> str:
        esc = m.group(1)
        if esc is not None:
            return _DQ_ESCAPES.get(esc, f"\\{esc}")
        return _lookup_var(m.group(2) or m.group(4), m.group(3) or "", env, environ)

    return _DQ_TOKEN_RE.sub(_replace, raw_val[1:i]), True


def parse_dotenv(text: str, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Parse a Docker Compose-compatible `.env` file into key/value pairs."""
    os_env = os.environ if environ is None else environ
    values: dict[str, str] = {}
    for raw_line in text.lstrip("\ufeff").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export") and len(line) > 6 and line[6].isspace():
            line = line[6:].lstrip()
        if "=" not in line:
            continue
        raw_key, raw_val = line.split("=", 1)
        key = raw_key.strip()
        if not _ENV_KEY_RE.match(key):
            continue
        stripped = raw_val.lstrip()
        if stripped.startswith("'"):
            val, ok = _parse_single_quoted(stripped)
            values[key] = val if ok else stripped.strip()
        elif stripped.startswith('"'):
            val, ok = _parse_double_quoted(stripped, values, os_env)
            values[key] = val if ok else stripped.strip()
        else:
            unquoted = _UNQUOTED_COMMENT_RE.split(raw_val, maxsplit=1)[0].strip()
            values[key] = _expand_vars(unquoted, values, os_env)
    return values


def load_dotenv(path: Path | None = None) -> tuple[dict[str, str], Result | None]:
    """Load `.env` if present; return parsed values and any file-level read error."""
    target = ENV_FILE if path is None else path
    if not target.exists():
        return {}, None
    try:
        text = target.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        return {}, Result(
            False,
            f"Couldn't read {target}: {exc}",
            f"Fix or remove {target} and run make doctor again.",
        )
    return parse_dotenv(text, environ=os.environ), None


def check_port(
    var: str,
    default: int,
    what: str,
    taken: set[int],
    dotenv: Mapping[str, str] | None = None,
) -> Result:
    if var in os.environ:
        raw = os.environ[var].strip()
        from_dotenv = False
    elif dotenv and var in dotenv:
        raw = dotenv[var].strip()
        from_dotenv = True
    else:
        raw = ""
        from_dotenv = False
    if raw and not (raw.isascii() and raw.isdigit() and 1 <= int(raw) <= 65535):
        fix = (
            f"Set {var}=<1-65535> in {ENV_FILE.name}" if from_dotenv else f"export {var}=<1-65535>"
        )
        return Result(False, f"{var}={raw!r} isn't a port number.", fix)
    port = int(raw) if raw else default
    label = f"Port {port}" + (f" ({var})" if raw else "")
    if port in taken:
        return Result(False, f"{label} is set twice.", f"Give {var} a port no other variable uses.")
    taken.add(port)
    if port_free(port):
        return Result(True, f"{label} free for {what}")
    spare = next((p for p in range(port + 80, port + 180) if port_free(p)), port + 80)
    return Result(False, f"{label} is taken. Free it, or run:", f"{var}={spare} make demo", True)


def checks() -> list[Result]:
    kind = wsl_kind()
    results = [r for r in (check_windows(kind), check_docker(kind), check_compose()) if r]
    results.append(check_tool("uv", "curl -LsSf https://astral.sh/uv/install.sh | sh"))
    make_fix = "xcode-select --install" if OS == "darwin" else "sudo apt install make"
    results.append(check_tool("make", make_fix))
    dotenv, dotenv_err = load_dotenv()
    if dotenv_err is not None:
        results.append(dotenv_err)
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
