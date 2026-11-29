# SPDX-License-Identifier: Apache-2.0
"""Preflight environment check for first-time self-hosters."""

from __future__ import annotations

import os
import platform
import re
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REQUIRED_PORTS: list[tuple[str, int, int]] = [
    # (env_var, default_port, suggested_alt_port)
    ("OTHOR_APP_PORT", 8000, 8080),
    ("OTHOR_MAILPIT_PORT", 8026, 8027),
    ("OTHOR_SMTP_PORT", 1026, 1027),
    ("OTHOR_META_DB_PORT", 5442, 5452),
    ("OTHOR_SALES_DW_PORT", 5443, 5453),
    ("OTHOR_ERP_DB_PORT", 3307, 3308),
]


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    message: str
    fix: str | None = None


def _run(cmd: list[str]) -> tuple[int, str]:
    """Run a command and return (returncode, combined_output)."""
    try:
        proc = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip()
    except FileNotFoundError:
        return 127, ""
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 1, str(exc)


def _extract_version(text: str) -> str | None:
    match = re.search(r"(\d+\.\d+)", text)
    return match.group(1) if match else None


def check_docker() -> CheckResult:
    rc, out = _run(["docker", "version"])
    if rc == 127:
        return CheckResult(
            ok=False,
            message="Docker is not installed or not on PATH.",
            fix="Install Docker Desktop (enable WSL integration on Windows) or Docker Engine, then re-run make doctor.",
        )

    has_server = re.search(r"^Server:", out, re.MULTILINE) is not None
    if rc != 0 or not has_server:
        return CheckResult(
            ok=False,
            message="Docker daemon is not answering.",
            fix="Start Docker Desktop (and enable Settings -> Resources -> WSL Integration on Windows) or run: sudo systemctl start docker",
        )

    docker_ver = _extract_version(out) or "installed"

    compose_rc, compose_out = _run(["docker", "compose", "version"])
    if compose_rc != 0 or not re.search(r"v?2\.\d+", compose_out):
        return CheckResult(
            ok=False,
            message=f"Docker {docker_ver} is running, but Compose v2 is missing.",
            fix="Install the Docker Compose v2 plugin (docker-compose-plugin) or update Docker Desktop.",
        )

    return CheckResult(
        ok=True,
        message=f"Docker {docker_ver} · daemon answering · Compose v2",
    )


def check_tools() -> list[CheckResult]:
    uv_rc, uv_out = _run(["uv", "--version"])
    make_rc, make_out = _run(["make", "--version"])

    uv_ok = uv_rc == 0
    make_ok = make_rc == 0

    if uv_ok and make_ok:
        uv_ver = _extract_version(uv_out) or "installed"
        make_ver = _extract_version(make_out) or "installed"
        return [CheckResult(ok=True, message=f"uv {uv_ver} · make {make_ver}")]

    results: list[CheckResult] = []
    if not uv_ok:
        results.append(
            CheckResult(
                ok=False,
                message="uv is not installed.",
                fix="curl -LsSf https://astral.sh/uv/install.sh | sh",
            )
        )
    else:
        uv_ver = _extract_version(uv_out) or "installed"
        results.append(CheckResult(ok=True, message=f"uv {uv_ver}"))

    if not make_ok:
        results.append(
            CheckResult(
                ok=False,
                message="make is not installed.",
                fix="sudo apt-get update && sudo apt-get install -y make",
            )
        )
    else:
        make_ver = _extract_version(make_out) or "installed"
        results.append(CheckResult(ok=True, message=f"make {make_ver}"))

    return results


def _read_proc_version() -> str:
    try:
        return Path("/proc/version").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def check_wsl() -> CheckResult | None:
    """Verify WSL 2 when running on Windows or inside WSL. Returns None on native Linux/macOS."""
    if sys.platform == "win32":
        return CheckResult(
            ok=False,
            message="Running in native Windows instead of WSL 2.",
            fix="wsl --install",
        )

    proc_version = _read_proc_version()
    release = platform.release()
    in_wsl = (
        "WSL_DISTRO_NAME" in os.environ
        or "microsoft" in proc_version.lower()
        or "microsoft" in release.lower()
    )
    if not in_wsl:
        return None

    is_wsl2 = (
        "WSL_INTEROP" in os.environ or "wsl2" in proc_version.lower() or "wsl2" in release.lower()
    )
    if not is_wsl2:
        distro = os.environ.get("WSL_DISTRO_NAME", "<distro>")
        return CheckResult(
            ok=False,
            message="Running in WSL 1. Convert it in PowerShell:",
            fix=f"wsl --set-version {distro} 2",
        )

    return CheckResult(ok=True, message="Running in WSL 2")


def _is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def check_ports(env: dict[str, str] | None = None) -> list[CheckResult]:
    environ = os.environ if env is None else env
    free_ports: list[int] = []
    failures: list[CheckResult] = []

    for env_var, default_port, suggested_alt in REQUIRED_PORTS:
        raw = environ.get(env_var, str(default_port)).strip()
        try:
            port = int(raw)
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            failures.append(
                CheckResult(
                    ok=False,
                    message=f"{env_var}={raw!r} is not a valid port.",
                    fix=f"{env_var}={default_port} make demo",
                )
            )
            continue

        if _is_port_free(port):
            free_ports.append(port)
        else:
            alt = suggested_alt if port != suggested_alt else port + 1
            failures.append(
                CheckResult(
                    ok=False,
                    message=f"Port {port} is taken. Free it, or run:",
                    fix=f"{env_var}={alt} make demo",
                )
            )

    if not failures:
        port_list = ", ".join(str(p) for p in free_ports)
        return [CheckResult(ok=True, message=f"Ports {port_list} are free")]

    return failures


def run_checks() -> list[CheckResult]:
    results: list[CheckResult] = [check_docker(), *check_tools()]
    wsl_result = check_wsl()
    if wsl_result is not None:
        results.append(wsl_result)
    results.extend(check_ports())
    return results


def format_results(results: list[CheckResult]) -> tuple[str, int]:
    lines: list[str] = []
    problems = 0

    for res in results:
        if res.ok:
            lines.append(f"✓ {res.message}")
        else:
            problems += 1
            lines.append(f"✗ {res.message}")
            if res.fix:
                lines.append(f"    {res.fix}")

    if problems == 0:
        lines.append("All checks passed.")
    elif problems == 1:
        lines.append("1 problem found.")
    else:
        lines.append(f"{problems} problems found.")

    return "\n".join(lines), problems


def main() -> int:
    output, problems = format_results(run_checks())
    print(output)
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
