# SPDX-License-Identifier: Apache-2.0
"""The self-host files follow the release (9 Dec 2026: the public example still pinned 0.24.0 at
0.55.1, so a self-host install got a release two months old): the example settings pin this
release's image, and install.sh writes every setting compose.selfhost.yml requires."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _version() -> str:
    return re.search(r'^version = "(.*)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)


def test_the_example_settings_pin_this_release() -> None:
    env = (ROOT / ".env.selfhost.example").read_text()
    assert re.search(r"^OTHOR_VERSION=(.*)$", env, re.M).group(1) == _version()


def test_the_installer_writes_what_compose_requires() -> None:
    compose = (ROOT / "compose.selfhost.yml").read_text()
    required = set(re.findall(r"\$\{(\w+):\?", compose))
    assert required == {"OTHOR_VERSION", "OTHOR_DOMAIN", "POSTGRES_PASSWORD"}
    script = (ROOT / "install.sh").read_text()
    for key in [*required, "OTHOR_SECRET_KEY", "OTHOR_SMTP_URL", "CADDYFILE"]:
        assert f"setenv {key} " in script, key
    # the files it downloads exist at these paths in the release
    files = re.search(r'^FILES="([^"]+)"', script, re.M).group(1).split()
    assert files and all((ROOT / f).is_file() for f in files), files


def test_the_installer_gets_one_archive_and_falls_back() -> None:
    """One request for the release (9 Dec 2026: a cold raw file took over a minute), then the files
    one by one if the archive fails; both paths extract the same FILES."""
    script = (ROOT / "install.sh").read_text()
    assert "https://codeload.github.com/$REPO/tar.gz/refs/tags/v$VERSION" in script
    assert 'for f in $FILES; do cp "$TMPD/$TOP/$f" "$f"; done' in script
    assert '"$RAW/v$VERSION/$f"' in script


def test_the_installer_is_valid_posix_sh() -> None:
    subprocess.run(["/bin/sh", "-n", str(ROOT / "install.sh")], check=True)


def test_each_install_folder_is_its_own_compose_project() -> None:
    """#239: `name: othor` made a second install in another folder reuse the first one's volumes,
    so its new password didn't match the old database. A new install is named after its folder;
    an install without COMPOSE_PROJECT_NAME keeps the old name and its data."""
    compose = (ROOT / "compose.selfhost.yml").read_text()
    assert "name: ${COMPOSE_PROJECT_NAME:-othor}" in compose
    script = (ROOT / "install.sh").read_text()
    assert 'setenv COMPOSE_PROJECT_NAME "$PROJECT"' in script


def _project_name(folder: Path) -> str:
    script = (ROOT / "install.sh").read_text()
    fn = re.search(r"^project_name\(\) \{\n(?:.*\n)*?\}\n", script, re.M)
    assert fn
    out = subprocess.run(
        ["/bin/sh", "-c", fn.group(0) + '\ncd "$1" && project_name', "sh", str(folder)],
        check=True,
        capture_output=True,
        text=True,
    )
    return out.stdout.strip()


def test_the_project_name_is_per_folder(tmp_path: Path) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    name = _project_name(one)
    assert re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name), name
    assert name == _project_name(one)
    assert name != _project_name(two)


def test_the_installer_notices_an_existing_database() -> None:
    """#239: before writing a new .env, say plainly that an existing database was found and
    offer to reuse it or start fresh."""
    script = (ROOT / "install.sh").read_text()
    assert "docker volume inspect othor_db-data" in script
    assert "Reuse that database" in script
    assert "start this install fresh" in script
    # the old install's password is typed without being shown
    assert 'ask_secret "The existing install' in script and "stty -echo" in script


def test_the_installer_survives_curl_pipe_sh() -> None:
    """`curl … | sh` (9 Dec 2026, live 0.55.2): `docker compose exec` read the rest of the script
    from stdin, so the install ended without its last lines (the address to open). The script runs
    from main on its last line, and every docker compose call reads /dev/null."""
    script = (ROOT / "install.sh").read_text()
    assert script.rstrip().endswith('main "$@"')
    for line in script.splitlines():
        if "docker compose" in line and any(w in line for w in (" exec ", " up ", " pull ")):
            assert "</dev/null" in line, line


@pytest.mark.parametrize("failed_step", ["exec", "run", ""])
def test_backup_publishes_only_after_both_exports(tmp_path: Path, failed_step: str) -> None:
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/bin/sh
case "$4" in
    exec) printf 'database dump' ;;
    run) printf 'data archive' ;;
    *) exit 2 ;;
esac
if [ "$4" = "$FAIL_STEP" ]; then exit 7; fi
""",
        encoding="utf-8",
    )
    docker.chmod(0o700)
    target = tmp_path / "backup snapshots"
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    result = subprocess.run(
        ["/bin/bash", str(ROOT / "scripts/selfhost/backup.sh"), str(target)],
        cwd=tmp_path,
        env={**env, "FAIL_STEP": failed_step},
        capture_output=True,
        text=True,
    )

    if failed_step:
        assert result.returncode == 7
        assert list(target.iterdir()) == []
    else:
        assert result.returncode == 0, result.stderr
        (backup,) = target.iterdir()
        assert backup.name.startswith("othor-")
        assert {file.name for file in backup.iterdir()} == {"db.dump", "data.tar.gz"}
        assert (backup / "db.dump").read_text() == "database dump"
        assert (backup / "data.tar.gz").read_text() == "data archive"


def _dockerfile_python_version() -> tuple[int, int, str]:
    dockerfile = (ROOT / "Dockerfile").read_text()
    versions = set(re.findall(r"^FROM python:(\d+\.\d+\.\d+)-slim@", dockerfile, re.M))
    assert len(versions) == 1, f"expected one pinned Python base version, got {sorted(versions)}"
    full = next(iter(versions))
    major_s, minor_s, _ = full.split(".")
    return int(major_s), int(minor_s), full


def _dockerfile_extras() -> tuple[str, ...]:
    dockerfile = (ROOT / "Dockerfile").read_text()
    sync_lines = re.findall(r"^RUN\s+uv sync\b.*$", dockerfile, re.M)
    assert sync_lines, "Dockerfile has no `uv sync` line"
    final_sync = sync_lines[-1]
    assert "--all-extras" not in final_sync, (
        "Dockerfile uses --all-extras; update this test to pass --all-extras to uv sync"
    )
    extras = re.findall(r"--extra(?:=|\s+)([A-Za-z0-9._-]+)", final_sync)
    return tuple(sorted(set(extras)))


def _dockerfile_css_platform_exprs(dockerfile: str) -> list[tuple[bool, str]]:
    """Extract `(is_check, expr)` for double-quoted `--platform` args to `build_css.py`."""
    exprs: list[tuple[bool, str]] = []
    for match in re.finditer(r'build_css\.py([^\n\\]*?)--platform\s+"', dockerfile):
        is_check = bool(re.search(r"(?:^|\s)--check(?:\s|$)", match.group(1)))
        start = match.end()
        i = start
        paren_depth = 0
        while i < len(dockerfile):
            ch = dockerfile[i]
            if ch == "$" and i + 1 < len(dockerfile) and dockerfile[i + 1] == "(":
                paren_depth += 1
                i += 2
                continue
            if ch == ")" and paren_depth > 0:
                paren_depth -= 1
            elif ch == '"' and paren_depth == 0:
                exprs.append((is_check, dockerfile[start:i]))
                break
            i += 1
        else:
            raise AssertionError(f"unterminated --platform argument in Dockerfile at {start}")
    return exprs


def _assert_css_platform_expr(expr: str) -> None:
    for target_arch, expected in (("arm64", "linux-arm64"), ("amd64", "linux-x64")):
        result = subprocess.run(
            ["/bin/sh", "-c", f'printf "%s" "{expr}"'],
            env={**os.environ, "TARGETARCH": target_arch},
            capture_output=True,
            text=True,
            check=True,
        )
        assert result.stdout == expected, (
            f"TARGETARCH={target_arch} produced {result.stdout!r}, expected {expected!r}"
        )


def test_dockerfile_and_css_support_arm64() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    stages = re.split(r"(?m)^FROM\s+", dockerfile)[1:]
    css_stages = [s for s in stages if re.search(r"build_css\.py[^\n\\]*--platform\b", s)]
    assert css_stages, "Dockerfile has no build stage invoking build_css.py --platform"
    for stage in css_stages:
        assert re.search(r"^\s*ARG\s+TARGETARCH\b", stage, re.M), (
            "Every Dockerfile stage calling build_css.py --platform must declare ARG TARGETARCH"
        )

    total_invocations = re.findall(r"build_css\.py[^\n\\]*--platform\b", dockerfile)
    exprs = _dockerfile_css_platform_exprs(dockerfile)
    assert len(exprs) == len(total_invocations) == 2, (
        f"expected double-quoted build and --check build_css.py invocations, got {exprs!r}"
    )
    assert {is_check for is_check, _ in exprs} == {False, True}, (
        f"expected one build and one --check invocation, got {exprs!r}"
    )
    for _, expr in exprs:
        _assert_css_platform_expr(expr)
        # Reversing the shell branches must fail the behavioral check.
        mutated = expr.replace("echo arm64 || echo x64", "echo x64 || echo arm64")
        assert mutated != expr
        with pytest.raises(AssertionError, match="expected 'linux-arm64'"):
            _assert_css_platform_expr(mutated)

    build_css = (ROOT / "scripts/build_css.py").read_text()
    arm_sha = re.search(r'"linux-arm64":\s*"([0-9a-f]{64})"', build_css)
    x64_sha = re.search(r'"linux-x64":\s*"([0-9a-f]{64})"', build_css)
    assert arm_sha, "scripts/build_css.py must pin a 64-hex SHA-256 for linux-arm64"
    assert x64_sha, "scripts/build_css.py must pin a 64-hex SHA-256 for linux-x64"
    assert arm_sha.group(1) != x64_sha.group(1), "linux-arm64 and linux-x64 SHA-256 must differ"
    for mapping in ('"aarch64": "arm64"', '"arm64": "arm64"', '"x86_64": "x64"', '"amd64": "x64"'):
        assert mapping in build_css, f"missing arch mapping in scripts/build_css.py: {mapping}"


def test_prod_dependencies_have_linux_arm64_wheels(tmp_path: Path) -> None:
    major, minor, _ = _dockerfile_python_version()
    root_extras = _dockerfile_extras()

    # Authoritative offline, wheel-only check via uv itself.
    # uv's highest explicit --python-platform alias is aarch64-manylinux_2_40
    # (<= Debian Trixie's glibc 2.41).
    uv = shutil.which("uv")
    assert uv is not None, "uv executable not found on PATH"
    assert (sys.version_info.major, sys.version_info.minor) == (major, minor)
    cmd = [
        uv,
        "sync",
        "--frozen",
        "--no-dev",
        "--dry-run",
        "--no-build",
        "--offline",
        "--no-install-project",
        "--python-platform",
        "aarch64-manylinux_2_40",
        "--python",
        sys.executable,
    ]
    for extra in root_extras:
        cmd.extend(["--extra", extra])
    uv_env = {
        **os.environ,
        "UV_NO_CONFIG": "1",
        "UV_CACHE_DIR": str(tmp_path / "uv-cache"),
        "UV_PROJECT_ENVIRONMENT": str(tmp_path / "uv-env"),
    }
    uv_env.pop("VIRTUAL_ENV", None)
    result = subprocess.run(cmd, cwd=ROOT, env=uv_env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or result.stdout
