# SPDX-License-Identifier: Apache-2.0
"""Preflight checks for first-time self-hosters (make doctor).

Checks Docker, uv, make, WSL 2 (on Windows), and required ports.
Exits 0 if all pass, non-zero otherwise.
"""

from __future__ import annotations

import os
import platform
import socket
import subprocess
import sys
from dataclasses import dataclass


@dataclass
class CheckResult:
    """Result of a single preflight check."""

    ok: bool
    message: str
    fix: str | None = None


def run_cmd(cmd: list[str]) -> tuple[int, str, str]:
    """Run a command and return (exit_code, stdout, stderr)."""
    try:
        result = subprocess.run(  # noqa: S603
            cmd, capture_output=True, text=True, timeout=10
        )
        return result.returncode, result.stdout.strip(), result.stderr.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        return -1, "", str(e)


def check_docker() -> CheckResult:
    """Check Docker is installed, daemon answers, and Compose v2 available."""
    # Check docker version has Server section
    code, stdout, _stderr = run_cmd(["docker", "version", "--format", "{{.Server.Version}}"])
    if code != 0 or not stdout:
        return CheckResult(
            ok=False,
            message="Docker not installed or daemon not answering",
            fix=(
                "Install Docker and start the daemon. On Linux: "
                "`sudo systemctl start docker`. On Windows/macOS: "
                "start Docker Desktop."
            ),
        )

    docker_version = stdout

    # Check Compose v2
    code, stdout, _stderr = run_cmd(["docker", "compose", "version"])
    if code != 0:
        return CheckResult(
            ok=False,
            message=(f"Docker {docker_version} · daemon answering ✗ Compose v2 not available"),
            fix=(
                "Update Docker to a version with Compose v2 "
                "(Docker Desktop 4.0+ or docker-compose-plugin on Linux)."
            ),
        )

    compose_version = stdout.split("\n")[0].replace("Docker Compose version ", "").strip()
    return CheckResult(
        ok=True,
        message=(f"Docker {docker_version} · daemon answering · Compose {compose_version}"),
    )


def check_uv() -> CheckResult:
    """Check uv is installed."""
    code, stdout, _stderr = run_cmd(["uv", "--version"])
    if code != 0:
        return CheckResult(
            ok=False,
            message="uv not installed",
            fix=(
                "Install uv: curl -LsSf https://astral.sh/uv/install.sh | sh "
                "or see docs.astral.sh/uv/getting-started/installation/"
            ),
        )

    uv_version = stdout.replace("uv ", "").strip()
    return CheckResult(ok=True, message=f"uv {uv_version}")


def check_make() -> CheckResult:
    """Check make is installed."""
    code, stdout, _stderr = run_cmd(["make", "--version"])
    if code != 0:
        return CheckResult(
            ok=False,
            message="make not installed",
            fix=(
                "Install make: on Ubuntu/Debian `sudo apt install make`, "
                "on Fedora `sudo dnf install make`, on macOS "
                "`xcode-select --install`."
            ),
        )

    # Extract version from output like "GNU Make 4.3"
    lines = stdout.split("\n")
    make_version = "unknown"
    if lines:
        make_version = lines[0].replace("GNU Make ", "").split(" ")[0]
    return CheckResult(ok=True, message=f"make {make_version}")


def check_wsl() -> CheckResult:
    """Check if running in WSL 2 (only relevant on Windows)."""
    if platform.system() != "Windows":
        return CheckResult(ok=True, message="Not on Windows; WSL check skipped")

    # Check if we're in WSL
    try:
        with open("/proc/version") as f:
            version_info = f.read().lower()
    except OSError:
        return CheckResult(
            ok=False,
            message="Cannot detect WSL version",
            fix=("Run in a WSL 2 terminal. In PowerShell: `wsl --set-version <distro> 2`."),
        )

    if "microsoft" not in version_info and "wsl" not in version_info:
        return CheckResult(
            ok=False,
            message="Not running in WSL",
            fix=("Run in a WSL 2 terminal. In PowerShell: `wsl --set-version <distro> 2`."),
        )

    # Check WSL version by running wsl.exe from Windows
    code, stdout, _stderr = run_cmd(["wsl.exe", "-l", "-v"])
    if code != 0:
        return CheckResult(
            ok=False,
            message="Cannot query WSL version (wsl.exe failed)",
            fix="Ensure WSL is installed. In PowerShell: `wsl --install`.",
        )

    # Parse output to find the current distro and its version
    # Output looks like:
    #   NAME            STATE           VERSION
    # * Ubuntu          Running         2
    lines = stdout.strip().split("\n")
    current_distro_version = None
    for line in lines[1:]:  # Skip header
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "*":
            # Current distro has * prefix, so version is at index 3
            if len(parts) >= 4:
                current_distro_version = parts[3]
            break
        else:
            # Non-current distro, version at index 2
            if len(parts) >= 3:
                current_distro_version = parts[2]
            break

    if current_distro_version == "2":
        return CheckResult(ok=True, message="Running in WSL 2")
    elif current_distro_version == "1":
        return CheckResult(
            ok=False,
            message="Running in WSL 1",
            fix=("Convert to WSL 2 in PowerShell: `wsl --set-version <distro> 2`."),
        )
    else:
        return CheckResult(
            ok=False,
            message="Could not determine WSL version",
            fix=("In PowerShell: `wsl -l -v` to check, then `wsl --set-version <distro> 2`."),
        )


def check_port(port: int, var_name: str, default: int) -> CheckResult:
    """Check if a port is free, honoring the override environment variable."""
    override = os.environ.get(var_name)
    port_to_check = int(override) if override and override.isdigit() else default

    var_msg = f" (via {var_name}={port_to_check})" if port_to_check != port else ""

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            result = s.connect_ex(("127.0.0.1", port_to_check))
            if result == 0:
                return CheckResult(
                    ok=False,
                    message=f"Port {port_to_check} is taken{var_msg}",
                    fix=(f"Free it, or run:\n    {var_name}={port_to_check + 1} make demo"),
                )
    except OSError as e:
        return CheckResult(
            ok=False,
            message=f"Cannot check port {port_to_check}: {e}",
            fix=f"Ensure port {port_to_check} is available.",
        )

    return CheckResult(ok=True, message=f"Port {port_to_check} free{var_msg}")


def main() -> int:
    """Run all preflight checks."""
    checks: list[CheckResult] = []

    # Docker, uv, make
    checks.append(check_docker())
    checks.append(check_uv())
    checks.append(check_make())

    # WSL check (Windows only)
    checks.append(check_wsl())

    # Port checks
    port_configs = [
        ("OTHOR_APP_PORT", 8000),
        ("OTHOR_MAILPIT_PORT", 8026),
        ("OTHOR_SMTP_PORT", 1026),
        ("OTHOR_META_DB_PORT", 5442),
        ("OTHOR_SALES_DW_PORT", 5443),
        ("OTHOR_ERP_DB_PORT", 3307),
    ]

    for var_name, default_port in port_configs:
        checks.append(check_port(default_port, var_name, default_port))

    # Print results
    problems = 0
    for check in checks:
        prefix = "✓" if check.ok else "✗"
        print(f"{prefix} {check.message}")
        if not check.ok:
            problems += 1
            if check.fix:
                # Indent fix lines
                for line in check.fix.split("\n"):
                    print(f"    {line}")

    if problems:
        print(f"\n{problems} problem{'s' if problems != 1 else ''} found.")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
