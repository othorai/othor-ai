# SPDX-License-Identifier: Apache-2.0
"""Preflight environment checks before running ``make demo``."""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

PORT_SPECS: tuple[tuple[str, int, int], ...] = (
    ("OTHOR_APP_PORT", 8000, 8080),
    ("OTHOR_MAILPIT_PORT", 8026, 8027),
    ("OTHOR_SMTP_PORT", 1026, 1027),
    ("OTHOR_META_DB_PORT", 5442, 5444),
    ("OTHOR_SALES_DW_PORT", 5443, 5445),
    ("OTHOR_ERP_DB_PORT", 3307, 3308),
)


@dataclass(frozen=True)
class CheckResult:
    """Outcome of a single preflight check."""

    ok: bool
    message: str


def _run_cmd(cmd: list[str], timeout: float = 5.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _extract_version(text: str) -> str | None:
    match = re.search(r"\bv?(\d+\.\d+(?:\.\d+)?)\b", text)
    return match.group(1) if match else None


def check_docker(
    which: Callable[[str], str | None] = shutil.which,
    run_cmd: Callable[[list[str]], subprocess.CompletedProcess[str] | None] = _run_cmd,
) -> list[CheckResult]:
    """Check Docker CLI, daemon Server response, and Compose v2."""
    if which("docker") is None:
        return [
            CheckResult(
                False,
                "Docker is not installed. Install Docker with Compose v2 (on Windows, turn on Docker Desktop Settings › Resources › WSL integration).",
            )
        ]

    ver_proc = run_cmd(["docker", "version"])
    ver_out = f"{ver_proc.stdout}\n{ver_proc.stderr}" if ver_proc else ""
    client_ver = _extract_version(ver_out)

    has_server = bool(
        ver_proc and ver_proc.returncode == 0 and re.search(r"(?m)^\s*Server:", ver_out)
    )
    if not has_server:
        return [
            CheckResult(
                False,
                "Docker daemon is not answering (docker version has no Server section). Start Docker Desktop and check Settings › Resources › WSL integration, or start the docker service.",
            )
        ]

    compose_proc = run_cmd(["docker", "compose", "version"])
    compose_out = f"{compose_proc.stdout}\n{compose_proc.stderr}" if compose_proc else ""
    compose_ver = _extract_version(compose_out)
    compose_major = int(compose_ver.split(".")[0]) if compose_ver else 0
    has_compose_v2 = bool(compose_proc and compose_proc.returncode == 0 and compose_major >= 2)
    if not has_compose_v2:
        return [
            CheckResult(
                False,
                "Docker Compose v2 is not available. Install or enable Compose v2 so 'docker compose version' reports v2+.",
            )
        ]

    ver_label = f"Docker {client_ver}" if client_ver else "Docker"
    compose_label = f"Compose v{compose_major}" if compose_major > 2 else "Compose v2"
    return [CheckResult(True, f"{ver_label} · daemon answering · {compose_label}")]


def check_tools(
    which: Callable[[str], str | None] = shutil.which,
    run_cmd: Callable[[list[str]], subprocess.CompletedProcess[str] | None] = _run_cmd,
) -> list[CheckResult]:
    """Check that uv and make are installed."""
    uv_ok = which("uv") is not None
    make_ok = which("make") is not None

    uv_ver: str | None = None
    if uv_ok:
        proc = run_cmd(["uv", "--version"])
        if proc and proc.returncode == 0:
            uv_ver = _extract_version(proc.stdout)

    make_ver: str | None = None
    if make_ok:
        proc = run_cmd(["make", "--version"])
        if proc and proc.returncode == 0:
            make_ver = _extract_version(proc.stdout)

    if uv_ok and make_ok:
        uv_label = f"uv {uv_ver}" if uv_ver else "uv"
        make_label = f"make {make_ver}" if make_ver else "make"
        return [CheckResult(True, f"{uv_label} · {make_label}")]

    results: list[CheckResult] = []
    if uv_ok:
        results.append(CheckResult(True, f"uv {uv_ver}" if uv_ver else "uv"))
    else:
        results.append(
            CheckResult(False, "uv is not installed. Install it: https://docs.astral.sh/uv/")
        )

    if make_ok:
        results.append(CheckResult(True, f"make {make_ver}" if make_ver else "make"))
    else:
        results.append(
            CheckResult(
                False,
                "make is not installed. Install it (e.g. 'sudo apt install make' on Ubuntu).",
            )
        )
    return results


def _read_proc_version() -> str:
    try:
        return Path("/proc/version").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def check_wsl(
    platform_name: str | None = None,
    proc_version: str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[CheckResult]:
    """On Windows or inside WSL, ensure we are running in WSL 2 rather than WSL 1 or PowerShell/cmd."""
    plat = platform_name if platform_name is not None else sys.platform
    environ = env if env is not None else os.environ

    if plat == "win32":
        return [
            CheckResult(
                False,
                "Running on Windows outside WSL. Use a WSL 2 terminal for make demo; PowerShell and cmd won't run the Makefile.",
            )
        ]

    if not plat.startswith("linux"):
        return []

    pv = proc_version if proc_version is not None else _read_proc_version()
    pv_lower = pv.lower()
    in_wsl = "microsoft" in pv_lower or "wsl" in pv_lower or "WSL_DISTRO_NAME" in environ
    if not in_wsl:
        return []

    if "wsl2" in pv_lower or "microsoft-standard" in pv_lower:
        return [CheckResult(True, "Running in WSL 2")]

    return [
        CheckResult(
            False,
            "Running in WSL 1. Convert it in PowerShell: wsl --set-version <distro> 2",
        )
    ]


def _is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def check_ports(
    env: Mapping[str, str] | None = None,
    port_free: Callable[[int], bool] = _is_port_free,
) -> list[CheckResult]:
    """Check that all six host ports (honouring OTHOR_*_PORT overrides) are free."""
    environ = env if env is not None else os.environ
    free_ports: list[int] = []
    failures: list[CheckResult] = []

    for var_name, default_port, suggested_alt in PORT_SPECS:
        raw = environ.get(var_name, "").strip()
        if raw:
            try:
                port = int(raw)
                if not 1 <= port <= 65535:
                    raise ValueError("out of range")
            except ValueError:
                failures.append(
                    CheckResult(
                        False,
                        f"{var_name}={raw!r} is not a valid port (1–65535). Set {var_name}={default_port}.",
                    )
                )
                continue
        else:
            port = default_port

        if port_free(port):
            free_ports.append(port)
        else:
            alt = suggested_alt if port != suggested_alt else port + 1
            failures.append(
                CheckResult(
                    False,
                    f"Port {port} is taken. Free it, or run: {var_name}={alt} make demo",
                )
            )

    if not failures:
        port_list = ", ".join(str(p) for p in free_ports)
        return [CheckResult(True, f"Ports {port_list} are free")]

    results: list[CheckResult] = []
    if free_ports:
        port_list = ", ".join(str(p) for p in free_ports)
        results.append(CheckResult(True, f"Ports {port_list} are free"))
    results.extend(failures)
    return results


def run_checks() -> list[CheckResult]:
    """Run all preflight checks and return their results."""
    results: list[CheckResult] = []
    results.extend(check_docker())
    results.extend(check_tools())
    results.extend(check_wsl())
    results.extend(check_ports())
    return results


def main() -> int:
    """CLI entrypoint for ``make doctor``."""
    results = run_checks()
    problems = 0
    for item in results:
        mark = "✓" if item.ok else "✗"
        print(f"{mark} {item.message}")
        if not item.ok:
            problems += 1

    if problems:
        noun = "problem" if problems == 1 else "problems"
        print(f"{problems} {noun} found.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
