# SPDX-License-Identifier: Apache-2.0
"""Preflight check for ``make demo``.

Run this before ``make demo`` to catch missing tools, a sleeping Docker daemon,
WSL 1 (Windows only), and occupied ports.  Every check emits one line:

    ✓  Docker 27.3 · daemon answering · Compose v2
    ✗  Port 8000 is taken. Free it, or run: OTHOR_APP_PORT=8080 make demo

Usage::

    python scripts/doctor.py          # used by  make doctor
    python scripts/doctor.py --json   # machine-readable output for tests

Exit 0 when every check passes; non-zero when at least one fails.

Standard-library only, Python 3.12, no network calls, no new dependencies.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

OK = "\u2713"
FAIL = "\u2717"


@dataclass
class Check:
    ok: bool
    message: str  # the single line printed to the user
    fix: str = ""  # extra fix hint (empty when ok=True)


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    def add(self, check: Check) -> None:
        self.checks.append(check)

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if not c.ok]

    @property
    def all_ok(self) -> bool:
        return not self.failed


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _run(cmd: list[str], *, timeout: int = 10) -> tuple[int, str, str]:
    """Run *cmd* and return (returncode, stdout, stderr).  Never raises."""
    try:
        result = subprocess.run(  # noqa: S603
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.returncode, result.stdout, result.stderr
    except FileNotFoundError:
        return 1, "", f"{cmd[0]}: command not found"
    except subprocess.TimeoutExpired:
        return 1, "", f"{cmd[0]}: timed out after {timeout}s"
    except OSError as exc:
        return 1, "", str(exc)


def _port_in_use(port: int) -> bool:
    """Return True when *port* on localhost is already bound."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _first_word(text: str) -> str:
    """Return the first non-empty word of *text*, or ''."""
    for tok in text.split():
        return tok
    return ""


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------


def check_docker() -> Check:
    """Docker installed + daemon up + Compose v2."""
    # 1. Is docker installed?
    rc, out, _err = _run(["docker", "--version"])
    if rc != 0:
        return Check(
            ok=False,
            message=f"{FAIL} Docker not found.",
            fix="Install Docker Desktop from https://docs.docker.com/get-docker/",
        )

    docker_ver = _first_word(out.replace(",", "").replace("Docker version", "").strip())

    # 2. Is the daemon running? (server section present)
    rc2, out2, _err2 = _run(["docker", "version", "--format", "{{.Server.Version}}"])
    if rc2 != 0 or not out2.strip():
        return Check(
            ok=False,
            message=f"{FAIL} Docker {docker_ver} installed but daemon is not running.",
            fix="Start Docker Desktop (or run: sudo systemctl start docker).",
        )

    daemon_ver = out2.strip()

    # 3. Compose v2 available?
    rc3, out3, _err3 = _run(["docker", "compose", "version", "--short"])
    if rc3 != 0:
        return Check(
            ok=False,
            message=f"{FAIL} Docker {daemon_ver} · daemon answering · Compose v2 not found.",
            fix=("Install Docker Compose v2: https://docs.docker.com/compose/install/"),
        )

    compose_ver = out3.strip()
    return Check(
        ok=True,
        message=f"{OK} Docker {daemon_ver} · daemon answering · Compose v2 {compose_ver}",
    )


def check_uv() -> Check:
    """uv installed."""
    rc, out, _err = _run(["uv", "--version"])
    if rc != 0:
        return Check(
            ok=False,
            message=f"{FAIL} uv not found.",
            fix="Install uv: curl -LsSf https://astral.sh/uv/install.sh | sh",
        )
    ver = _first_word(out.replace("uv", "").strip())
    return Check(ok=True, message=f"{OK} uv {ver}")


def check_make() -> Check:
    """make installed."""
    rc, out, _err = _run(["make", "--version"])
    if rc != 0:
        return Check(
            ok=False,
            message=f"{FAIL} make not found.",
            fix=(
                "macOS: xcode-select --install  "
                "Linux: sudo apt-get install build-essential  "
                "Windows/WSL: sudo apt-get install make"
            ),
        )
    # 'GNU Make 4.3\n...' → take version after 'GNU Make '
    ver = ""
    for line in out.splitlines():
        if line.startswith("GNU Make"):
            ver = line.split("GNU Make", 1)[-1].strip()
            break
    return Check(ok=True, message=f"{OK} make {ver}")


def check_wsl() -> Check:
    """On Windows/WSL: must be WSL 2, not WSL 1."""
    # Only meaningful when running inside WSL.
    # We detect WSL by looking for 'microsoft' in /proc/version.
    proc_version_path = "/proc/version"
    try:
        proc_version = open(proc_version_path).read().lower()  # noqa: SIM115
    except OSError:
        # Not on Linux / not in WSL — skip this check.
        return Check(ok=True, message=f"{OK} WSL check skipped (not running on Windows/WSL)")

    if "microsoft" not in proc_version:
        return Check(ok=True, message=f"{OK} WSL check skipped (native Linux)")

    # We are inside WSL.  Read the WSL version from /proc/sys/fs/binfmt_misc/WSLInterop-late
    # or fall back to the wslpath / wsl.exe approach.  The most reliable signal is
    # /proc/version: WSL 1 says "Microsoft" only; WSL 2 ships a real Linux kernel built
    # by Microsoft and includes "WSL2" in the string.
    if "wsl2" in proc_version:
        return Check(ok=True, message=f"{OK} Running in WSL 2")

    # Fallback: check /run/WSL (created by WSL 2 interop)
    if os.path.exists("/run/WSL"):
        return Check(ok=True, message=f"{OK} Running in WSL 2")

    distro = os.environ.get("WSL_DISTRO_NAME", "<distro>")
    return Check(
        ok=False,
        message=f"{FAIL} Running in WSL 1. Convert it in PowerShell:",
        fix=f"wsl --set-version {distro} 2",
    )


# Port → (env-var override, friendly name in fix message)
_PORT_MAP: dict[int, tuple[str, str]] = {
    8000: ("OTHOR_APP_PORT", "make demo"),
    8026: ("OTHOR_MAILPIT_PORT", "make demo"),
    1026: ("OTHOR_SMTP_PORT", "make demo"),
    5442: ("OTHOR_META_DB_PORT", "make demo"),
    5443: ("OTHOR_SALES_DW_PORT", "make demo"),
    3307: ("OTHOR_ERP_DB_PORT", "make demo"),
}


def check_ports() -> list[Check]:
    """Each required port is free (honouring OTHOR_*_PORT overrides)."""
    results: list[Check] = []
    for default_port, (env_var, cmd_suffix) in _PORT_MAP.items():
        raw = os.environ.get(env_var, "")
        try:
            port = int(raw) if raw else default_port
        except ValueError:
            port = default_port

        if _port_in_use(port):
            results.append(
                Check(
                    ok=False,
                    message=f"{FAIL} Port {port} is taken.",
                    fix=f"Free it, or run: {env_var}=<free_port> {cmd_suffix}",
                )
            )
        else:
            results.append(Check(ok=True, message=f"{OK} Port {port} is free"))
    return results


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def run_checks() -> Report:
    report = Report()
    report.add(check_docker())
    report.add(check_uv())
    report.add(check_make())
    report.add(check_wsl())
    for port_check in check_ports():
        report.add(port_check)
    return report


def _print_report(report: Report) -> None:
    for check in report.checks:
        print(check.message)
        if not check.ok and check.fix:
            print(f"    → {check.fix}")

    n = len(report.failed)
    if n == 0:
        print("\nAll checks passed. Run: make demo")
    else:
        plural = "problem" if n == 1 else "problems"
        print(f"\n{n} {plural} found.")


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    report = run_checks()

    if "--json" in args:
        payload = [
            {
                "ok": c.ok,
                "message": c.message,
                "fix": c.fix,
            }
            for c in report.checks
        ]
        print(json.dumps(payload, indent=2))
    else:
        _print_report(report)

    return 0 if report.all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
