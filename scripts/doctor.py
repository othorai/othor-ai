# SPDX-License-Identifier: Apache-2.0
<<<<<<< HEAD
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
=======
"""Preflight for a first-time self-hoster: run it before `make demo`.

    make doctor          # or: python3 scripts/doctor.py

Checks what the README's "See it in 5 minutes" needs (Docker with a running daemon and
Compose v2, uv, make, WSL 2 on Windows, and the stack's six host ports) and prints one line
per check. Every failed check says how to fix it. Exits 0 when everything passes.
Standard library only and no network calls, so it runs before anything is installed.
>>>>>>> upstream/main
"""

from __future__ import annotations

<<<<<<< HEAD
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
=======
import io
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass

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


def check_port(var: str, default: int, what: str, taken: set[int]) -> Result:
    raw = os.environ.get(var, "").strip()
    if raw and not (raw.isdigit() and 1 <= int(raw) <= 65535):
        return Result(False, f"{var}={raw!r} isn't a port number.", f"export {var}=<1-65535>")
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
    taken: set[int] = set()
    results += [check_port(var, default, what, taken) for var, default, what in PORTS]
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
>>>>>>> upstream/main


if __name__ == "__main__":
    sys.exit(main())
