# SPDX-License-Identifier: Apache-2.0
"""Check whether the local machine meets Othor AI's self-hosting prerequisites."""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
import sys

# Host ports used by docker-compose.yml, with their environment overrides.
PORTS: tuple[tuple[str, int], ...] = (
    ("OTHOR_APP_PORT", 8000),
    ("OTHOR_MAILPIT_PORT", 8026),
    ("OTHOR_SMTP_PORT", 1026),
    ("OTHOR_META_DB_PORT", 5442),
    ("OTHOR_SALES_DW_PORT", 5443),
    ("OTHOR_ERP_DB_PORT", 3307),
)


def report(label: str, ok: bool, detail: str, fix: str | None = None) -> bool:
    """Print one check result and its fix, if it failed."""
    symbol = "✓" if ok else "✗"
    print(f"{symbol} {label}: {detail}")

    if not ok and fix:
        print(f"  Fix: {fix}")

    return ok


def check_docker() -> tuple[bool, bool]:
    """Check that Docker is installed and its daemon is responding."""
    docker_path = shutil.which("docker")

    cli_ok = report(
        "Docker CLI",
        docker_path is not None,
        f"found at {docker_path}" if docker_path else "docker executable not found",
        "Install Docker (Docker Desktop on Windows), then reopen your terminal.",
    )

    if not cli_ok:
        daemon_ok = report(
            "Docker daemon",
            False,
            "not checked because the Docker CLI is missing",
            "Install Docker, start Docker Desktop, and enable WSL integration if using WSL 2.",
        )
        return cli_ok, daemon_ok
    assert docker_path is not None

    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments; executable resolved via shutil.which
            [docker_path, "version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        result = None

    if result is None:
        daemon_ok = report(
            "Docker daemon",
            False,
            "docker version timed out",
            "Start Docker Desktop and enable WSL integration for your distribution.",
        )
    else:
        output = result.stdout + result.stderr
        has_client = "Client:" in output
        has_server = "Server:" in output
        daemon_ok = report(
            "Docker daemon",
            result.returncode == 0 and has_client and has_server,
            "Client and Server are responding"
            if result.returncode == 0 and has_client and has_server
            else "Docker Server section is unavailable",
            "Start Docker Desktop and enable WSL integration (Settings → Resources → WSL integration).",
        )

    return cli_ok, daemon_ok


def check_compose() -> bool:
    """Check that Docker Compose v2 is available."""
    docker_path = shutil.which("docker")
    if docker_path is None:
        return report(
            "Docker Compose",
            False,
            "not checked because the Docker CLI is missing",
            "Install Docker with Compose v2, then reopen your terminal.",
        )

    try:
        result = subprocess.run(  # noqa: S603 - fixed arguments; executable resolved via shutil.which
            [docker_path, "compose", "version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        return report(
            "Docker Compose",
            False,
            "version check timed out",
            "Install or enable Docker Compose v2.",
        )

    output = result.stdout + result.stderr
    match = re.search(r"\b[vV]?(\d+)\.(\d+)(?:\.(\d+))?", output)

    compose_ok = result.returncode == 0 and match is not None and int(match.group(1)) >= 2

    detail = (
        f"version {match.group(0)}"
        if compose_ok and match
        else f"Compose v2 not found ({output.strip() or 'no version output'})"
    )

    return report(
        "Docker Compose",
        compose_ok,
        detail,
        "Install or enable Docker Compose v2 (Docker Desktop includes Compose).",
    )


def check_command(name: str, fix: str) -> bool:
    """Check whether a required command is available on PATH."""
    path = shutil.which(name)

    return report(
        name,
        path is not None,
        f"found at {path}" if path else "command not found",
        fix,
    )


def check_tools() -> tuple[bool, bool]:
    """Check the required uv and make commands."""
    uv_ok = check_command(
        "uv",
        "Install uv using https://docs.astral.sh/uv/.",
    )

    make_ok = check_command(
        "make",
        "On Ubuntu in WSL, run: sudo apt install make",
    )

    return uv_ok, make_ok


def check_platform() -> bool:
    """Check that Windows users are running inside WSL 2."""
    system = platform.system()
    release = platform.release().lower()

    is_wsl = "microsoft" in release or bool(os.environ.get("WSL_INTEROP"))
    is_wsl2 = "wsl2" in release or "microsoft-standard" in release

    if system == "Windows":
        return report(
            "Windows / WSL",
            False,
            "running directly on Windows",
            "Open a WSL 2 terminal. In PowerShell, run 'wsl -l -v'; "
            "if needed, convert with 'wsl --set-version <distro> 2'.",
        )

    if is_wsl and not is_wsl2:
        return report(
            "Windows / WSL",
            False,
            f"WSL 1 detected (kernel: {platform.release()})",
            "In PowerShell, run 'wsl -l -v', then "
            "'wsl --set-version <distro> 2'. Enable Docker Desktop WSL integration "
            "under Settings → Resources → WSL integration.",
        )

    if is_wsl2:
        detail = f"WSL 2 detected (kernel: {platform.release()})"
    elif system in {"Linux", "Darwin"}:
        detail = f"{system} host; WSL is not required"
    else:
        detail = f"unsupported host platform: {system}"

    return report(
        "Windows / WSL",
        system in {"Linux", "Darwin"} and (not is_wsl or is_wsl2),
        detail,
    )


def check_ports() -> bool:
    """Check whether all required host ports are available."""
    all_ok = True

    for env_name, default_port in PORTS:
        raw_port = os.environ.get(env_name, str(default_port))

        try:
            port = int(raw_port)
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            all_ok = (
                report(
                    f"Port {env_name}",
                    False,
                    f"invalid port value: {raw_port!r}; expected 1–65535",
                    f"Set {env_name} to an available port between 1 and 65535.",
                )
                and all_ok
            )
            continue

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", port))

            port_ok = True
            detail = f"{port} is available"

        except OSError:
            port_ok = False
            detail = f"{port} is already in use or unavailable"

        fix = (
            f"Stop the process using port {port}, or choose another free port "
            f"with {env_name}=<port> before running make doctor or make dev."
        )

        all_ok = (
            report(
                f"Port {env_name}",
                port_ok,
                detail,
                fix,
            )
            and all_ok
        )

    return all_ok


def main() -> int:
    """Run all prerequisite checks and return an appropriate exit code."""
    print("Checking Othor AI self-hosting prerequisites...\n")

    results = [
        *check_docker(),
        check_compose(),
        *check_tools(),
        check_platform(),
        check_ports(),
    ]

    passed = sum(results)
    total = len(results)

    print(f"\nResults: {passed}/{total} checks passed.")

    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
