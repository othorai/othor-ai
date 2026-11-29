# SPDX-License-Identifier: Apache-2.0
"""Check whether this machine is ready to run the local Othor demo."""

from __future__ import annotations

import os
import platform
import re
import socket
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Check:
    """One human-readable preflight result."""

    passed: bool
    detail: str
    fix: str | None = None

    def display(self) -> str:
        line = f"{'✓' if self.passed else '✗'} {self.detail}"
        return line if self.fix is None else f"{line}\n    {self.fix}"


PORTS: tuple[tuple[str, int], ...] = (
    ("OTHOR_APP_PORT", 8000),
    ("OTHOR_MAILPIT_PORT", 8026),
    ("OTHOR_SMTP_PORT", 1026),
    ("OTHOR_META_DB_PORT", 5442),
    ("OTHOR_SALES_DW_PORT", 5443),
    ("OTHOR_ERP_DB_PORT", 3307),
)

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]
PortProbe = Callable[[int], bool]
ROOT = Path(__file__).resolve().parents[1]


def run_command(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run a local command, preserving output for a concise diagnosis."""
    return subprocess.run(args, capture_output=True, check=False, text=True)  # noqa: S603


def command_text(result: subprocess.CompletedProcess[str]) -> str:
    return f"{result.stdout}\n{result.stderr}".strip()


def version(text: str) -> str | None:
    """Return the first version-looking value in a command's output."""
    match = re.search(r"\b(?:v)?(\d+(?:\.\d+)+)", text)
    return match.group(1) if match else None


def check_docker(runner: Runner = run_command) -> list[Check]:
    """Check the CLI, daemon and Compose v2 separately for actionable failures."""
    try:
        installed = runner(("docker", "--version"))
    except OSError:
        return [
            Check(
                False,
                "Docker is not installed.",
                "Install Docker Desktop with Compose v2, then run: docker version",
            )
        ]
    if installed.returncode != 0:
        return [
            Check(
                False,
                "Docker is not installed.",
                "Install Docker Desktop with Compose v2, then run: docker version",
            )
        ]

    docker_version = version(command_text(installed)) or "installed"
    try:
        daemon = runner(("docker", "version"))
    except OSError:
        daemon = subprocess.CompletedProcess(("docker", "version"), 1, "", "")
    if daemon.returncode != 0 or "Server:" not in command_text(daemon):
        return [
            Check(
                False,
                f"Docker {docker_version} is installed, but its daemon is not answering.",
                "Start Docker Desktop, then run: docker version",
            )
        ]

    docker = Check(True, f"Docker {docker_version} · daemon answering")
    try:
        compose = runner(("docker", "compose", "version"))
    except OSError:
        compose = subprocess.CompletedProcess(("docker", "compose", "version"), 1, "", "")
    compose_text = command_text(compose)
    compose_version = version(compose_text)
    if compose.returncode != 0 or "compose" not in compose_text.lower() or compose_version is None:
        return [
            docker,
            Check(
                False,
                "Docker Compose v2 is unavailable.",
                "Install Docker Desktop with Compose v2, then run: docker compose version",
            ),
        ]
    return [docker, Check(True, f"Compose v{compose_version}")]


def check_tool(name: str, command: Sequence[str], fix: str, runner: Runner = run_command) -> Check:
    try:
        result = runner(command)
    except OSError:
        result = subprocess.CompletedProcess(command, 1, "", "")
    found = version(command_text(result))
    if result.returncode == 0:
        return Check(True, f"{name} {found or 'is installed'}")
    return Check(False, f"{name} is not installed.", fix)


def is_wsl(release: str, environ: Mapping[str, str]) -> bool:
    return "microsoft" in release.lower() or "WSL_INTEROP" in environ


def check_windows(
    *,
    system: str = sys.platform,
    release: str | None = None,
    environ: Mapping[str, str] = os.environ,
) -> list[Check]:
    """Require WSL 2 on Windows, while leaving Linux and macOS alone."""
    kernel = release if release is not None else platform.release()
    if system == "win32":
        return [
            Check(
                False,
                "Windows needs a WSL 2 terminal.",
                "Open a WSL 2 terminal; PowerShell and cmd won't run the Makefile.",
            )
        ]
    if not is_wsl(kernel, environ):
        return []
    if "wsl2" in kernel.lower() or "microsoft-standard" in kernel.lower():
        return [Check(True, "Running in WSL 2")]
    return [
        Check(
            False,
            "Running in WSL 1.",
            "Convert it in PowerShell: wsl --set-version <distro> 2",
        )
    ]


def port_is_free(port: int) -> bool:
    """Ask the OS whether a TCP host port can be bound right now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def read_dotenv(path: Path = ROOT / ".env") -> dict[str, str]:
    """Read simple Compose-style KEY=VALUE entries without evaluating a shell file."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith("export "):
            text = text.removeprefix("export ").lstrip()
        key, separator, value = text.partition("=")
        if not separator or not key.strip():
            continue
        value = re.sub(r"\s+#.*$", "", value).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def configured_ports(
    environ: Mapping[str, str], dotenv: Mapping[str, str]
) -> tuple[dict[str, int], list[Check]]:
    ports: dict[str, int] = {}
    checks: list[Check] = []
    for variable, default in PORTS:
        raw = environ.get(variable, dotenv.get(variable, str(default)))
        try:
            port = int(raw)
        except ValueError:
            port = 0
        if not 1 <= port <= 65535:
            checks.append(
                Check(
                    False,
                    f"{variable}={raw!r} is not a valid TCP port.",
                    f"Set {variable} to 1–65535.",
                )
            )
        else:
            ports[variable] = port
    return ports, checks


def check_ports(
    environ: Mapping[str, str] = os.environ,
    probe: PortProbe = port_is_free,
    dotenv: Mapping[str, str] | None = None,
) -> list[Check]:
    ports, checks = configured_ports(environ, read_dotenv() if dotenv is None else dotenv)
    owners: dict[int, list[str]] = {}
    for variable, port in ports.items():
        owners.setdefault(port, []).append(variable)
    for port, variables in owners.items():
        if len(variables) > 1:
            checks.append(
                Check(
                    False,
                    f"Port {port} is configured for both {variables[0]} and {variables[1]}.",
                    f"Set {variables[1]} to a different free port before make demo.",
                )
            )
    duplicate_ports = {port for port, variables in owners.items() if len(variables) > 1}
    for variable, port in ports.items():
        if port in duplicate_ports:
            continue
        if probe(port):
            checks.append(Check(True, f"Port {port} is free ({variable})"))
        else:
            checks.append(
                Check(
                    False,
                    f"Port {port} is taken ({variable}).",
                    f"Free it, or run: {variable}={port + 1} make demo",
                )
            )
    return checks


def checks(
    *,
    runner: Runner = run_command,
    environ: Mapping[str, str] = os.environ,
    system: str = sys.platform,
    release: str | None = None,
    probe: PortProbe = port_is_free,
    dotenv: Mapping[str, str] | None = None,
) -> list[Check]:
    return [
        *check_docker(runner),
        check_tool(
            "uv",
            ("uv", "--version"),
            "Install uv from https://docs.astral.sh/uv/, then run: uv --version",
            runner,
        ),
        check_tool(
            "make",
            ("make", "--version"),
            "Install make (Ubuntu: sudo apt install make), then run: make --version",
            runner,
        ),
        *check_windows(system=system, release=release, environ=environ),
        *check_ports(environ, probe, dotenv),
    ]


def main() -> int:
    results = checks()
    for result in results:
        print(result.display())
    problems = sum(not result.passed for result in results)
    print(f"{problems} problem{'s' if problems != 1 else ''} found.")
    return int(problems > 0)


if __name__ == "__main__":
    raise SystemExit(main())
