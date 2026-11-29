# SPDX-License-Identifier: Apache-2.0
"""Preflight environment checks before running `make demo` or `make dev`."""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

PORT_SPECS: tuple[tuple[str, int, int], ...] = (
    ("OTHOR_APP_PORT", 8000, 8080),
    ("OTHOR_MAILPIT_PORT", 8026, 8126),
    ("OTHOR_SMTP_PORT", 1026, 1126),
    ("OTHOR_META_DB_PORT", 5442, 5542),
    ("OTHOR_SALES_DW_PORT", 5443, 5543),
    ("OTHOR_ERP_DB_PORT", 3307, 3407),
)


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    message: str


def _short_version(text: str) -> str | None:
    match = re.search(r"v?(\d+\.\d+)(?:\.\d+)?", text)
    return match.group(1) if match else None


def _run_cmd(args: list[str]) -> subprocess.CompletedProcess[str] | None:
    exe = shutil.which(args[0])
    if exe is None:
        return None
    try:
        return subprocess.run(  # noqa: S603
            [exe, *args[1:]],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(
            args=[exe, *args[1:]], returncode=1, stdout="", stderr=""
        )


def check_docker() -> CheckResult:
    version_res = _run_cmd(["docker", "version"])
    if version_res is None:
        return CheckResult(
            ok=False,
            message=(
                "Docker is not installed. Install Docker Desktop (or Docker Engine with Compose v2), "
                "and on Windows turn on WSL integration (Settings › Resources › WSL integration)."
            ),
        )

    client_ver = _short_version(version_res.stdout) or _short_version(version_res.stderr)
    ver_label = f"Docker {client_ver}" if client_ver else "Docker"
    has_server = bool(re.search(r"(?m)^Server:", version_res.stdout))

    if version_res.returncode != 0 or not has_server:
        return CheckResult(
            ok=False,
            message=(
                f"{ver_label} · daemon not answering. Start Docker Desktop "
                "(on Windows, check Settings › Resources › WSL integration) so "
                "`docker version` answers with both a Client and a Server section."
            ),
        )

    compose_res = _run_cmd(["docker", "compose", "version"])
    if compose_res is None or compose_res.returncode != 0:
        return CheckResult(
            ok=False,
            message=(
                f"{ver_label} · daemon answering · Compose v2 missing. "
                "Install the Docker Compose v2 plugin so `docker compose version` succeeds."
            ),
        )

    compose_ver = _short_version(compose_res.stdout)
    if compose_ver is not None:
        major = int(compose_ver.split(".", 1)[0])
        if major < 2:
            return CheckResult(
                ok=False,
                message=(
                    f"{ver_label} · daemon answering · Compose v{compose_ver} found (need v2). "
                    "Upgrade to Docker Compose v2."
                ),
            )

    return CheckResult(
        ok=True,
        message=f"{ver_label} · daemon answering · Compose v2",
    )


def check_tools() -> list[CheckResult]:
    uv_res = _run_cmd(["uv", "--version"])
    make_res = _run_cmd(["make", "--version"])

    uv_ok = uv_res is not None and uv_res.returncode == 0
    make_ok = make_res is not None and make_res.returncode == 0

    uv_ver = _short_version(uv_res.stdout) if uv_ok and uv_res is not None else None
    make_ver = _short_version(make_res.stdout) if make_ok and make_res is not None else None

    if uv_ok and make_ok:
        uv_label = f"uv {uv_ver}" if uv_ver else "uv"
        make_label = f"make {make_ver}" if make_ver else "make"
        return [CheckResult(ok=True, message=f"{uv_label} · {make_label}")]

    results: list[CheckResult] = []
    if not uv_ok:
        results.append(
            CheckResult(
                ok=False,
                message=(
                    "uv is not installed. Install it from https://docs.astral.sh/uv/ "
                    "(e.g. `curl -LsSf https://astral.sh/uv/install.sh | sh`)."
                ),
            )
        )
    if not make_ok:
        results.append(
            CheckResult(
                ok=False,
                message=(
                    "make is not installed. Install it (e.g. `sudo apt install make` on Ubuntu, "
                    "or Xcode Command Line Tools on macOS)."
                ),
            )
        )
    return results


def _read_proc_version() -> str:
    try:
        return Path("/proc/version").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def check_wsl(
    platform: str | None = None,
    proc_version: str | None = None,
    env: Mapping[str, str] | None = None,
) -> CheckResult | None:
    plat = platform if platform is not None else sys.platform
    active_env = os.environ if env is None else env

    if plat == "win32":
        return CheckResult(
            ok=False,
            message=(
                "Running on Windows outside WSL 2. Use a WSL 2 terminal "
                "(check `wsl -l -v` in PowerShell, or convert with `wsl --set-version <distro> 2`)."
            ),
        )

    if not plat.startswith("linux"):
        return None

    version_text = _read_proc_version() if proc_version is None else proc_version
    lower = version_text.lower()
    is_wsl = (
        "microsoft" in lower
        or "wsl" in lower
        or "WSL_DISTRO_NAME" in active_env
        or "WSL_INTEROP" in active_env
    )
    if not is_wsl:
        return None

    is_wsl2 = "wsl2" in lower or "microsoft-standard" in lower or "WSL_INTEROP" in active_env
    if not is_wsl2:
        return CheckResult(
            ok=False,
            message="Running in WSL 1. Convert it in PowerShell:\n    wsl --set-version <distro> 2",
        )

    return CheckResult(ok=True, message="Windows WSL 2")


def _is_port_free(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", port))
            return True
    except OSError:
        return False


def check_ports(env: Mapping[str, str] | None = None) -> list[CheckResult]:
    active_env = os.environ if env is None else env
    resolved: list[tuple[str, int, int]] = []
    problems: list[CheckResult] = []

    for env_var, default_port, fallback_port in PORT_SPECS:
        raw = active_env.get(env_var, "").strip()
        if not raw:
            port = default_port
        else:
            try:
                port = int(raw)
            except ValueError:
                problems.append(
                    CheckResult(
                        ok=False,
                        message=(
                            f"{env_var}={raw!r} is not a valid port number. Run:\n"
                            f"    {env_var}={fallback_port} make demo"
                        ),
                    )
                )
                continue
            if not (1 <= port <= 65535):
                problems.append(
                    CheckResult(
                        ok=False,
                        message=(
                            f"{env_var}={port} is out of range (1–65535). Run:\n"
                            f"    {env_var}={fallback_port} make demo"
                        ),
                    )
                )
                continue
        resolved.append((env_var, port, fallback_port))

    for env_var, port, fallback_port in resolved:
        if not _is_port_free(port):
            alt = fallback_port if port != fallback_port else port + 1
            problems.append(
                CheckResult(
                    ok=False,
                    message=f"Port {port} is taken. Free it, or run:\n    {env_var}={alt} make demo",
                )
            )

    if problems:
        return problems

    port_list = ", ".join(str(port) for _, port, _ in resolved)
    return [CheckResult(ok=True, message=f"Ports {port_list} free")]


def run_checks(
    platform: str | None = None,
    proc_version: str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[CheckResult]:
    results: list[CheckResult] = [check_docker(), *check_tools()]
    wsl_result = check_wsl(platform=platform, proc_version=proc_version, env=env)
    if wsl_result is not None:
        results.append(wsl_result)
    results.extend(check_ports(env=env))
    return results


def main(argv: list[str] | None = None) -> int:
    _ = argv
    results = run_checks()
    problems = 0
    for item in results:
        mark = "✓" if item.ok else "✗"
        if not item.ok:
            problems += 1
        print(f"{mark} {item.message}")

    if problems == 0:
        print("0 problems found.")
        return 0

    noun = "problem" if problems == 1 else "problems"
    print(f"{problems} {noun} found.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
