# SPDX-License-Identifier: Apache-2.0
"""The self-host files follow the release (9 Dec 2026: the public example still pinned 0.24.0 at
0.55.1, so a self-host install got a release two months old): the example settings pin this
release's image, and install.sh writes every setting compose.selfhost.yml requires."""

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from packaging.markers import InvalidMarker, Marker
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import InvalidWheelFilename, parse_wheel_filename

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


def _dockerfile_extras(root_pkg: dict[str, Any]) -> tuple[str, ...]:
    dockerfile = (ROOT / "Dockerfile").read_text()
    sync_lines = re.findall(r"^RUN\s+uv sync\b.*$", dockerfile, re.M)
    assert sync_lines, "Dockerfile has no `uv sync` line"
    final_sync = sync_lines[-1]
    if "--all-extras" in final_sync:
        return tuple(sorted(root_pkg.get("optional-dependencies", {})))
    extras = re.findall(r"--extra(?:=|\s+)([A-Za-z0-9._-]+)", final_sync)
    return tuple(sorted(set(extras)))


def _linux_arm64_env(major: int, minor: int, full: str) -> dict[str, str]:
    return {
        "os_name": "posix",
        "sys_platform": "linux",
        "platform_machine": "aarch64",
        "platform_system": "Linux",
        "platform_release": "",
        "platform_version": "",
        "platform_python_implementation": "CPython",
        "implementation_name": "cpython",
        "implementation_version": full,
        "python_version": f"{major}.{minor}",
        "python_full_version": full,
    }


def _eval_marker(marker: str, env: dict[str, str]) -> bool:
    """Evaluate a PEP 508 marker using `packaging.markers.Marker` (bundled via pytest/uv.lock)."""
    return Marker(marker).evaluate(env)


def _applies(marker: str | None, env: dict[str, str]) -> bool:
    return True if not marker else _eval_marker(marker, env)


def _pkg_applies(pkg: dict[str, Any], env: dict[str, str]) -> bool:
    markers = pkg.get("resolution-markers")
    if not markers:
        return True
    return any(_eval_marker(str(m), env) for m in markers)


def _is_linux_arm64_wheel(
    url: str, major: int, minor: int, *, max_glibc: tuple[int, int] | None = None
) -> bool:
    filename = url.split("#", 1)[0].split("?", 1)[0].rsplit("/", 1)[-1]
    if not filename.endswith(".whl"):
        return False
    try:
        _, _, _, wheel_tags = parse_wheel_filename(filename)
    except InvalidWheelFilename:
        return False

    glibc_major, glibc_minor = max_glibc if max_glibc is not None else (2, 40)
    assert glibc_major == 2, f"unsupported glibc major version: {glibc_major}"
    platforms = [f"manylinux_2_{v}_aarch64" for v in range(glibc_minor, 16, -1)]
    if glibc_minor >= 17:
        platforms.append("manylinux2014_aarch64")

    allowed = set(cpython_tags(python_version=(major, minor), platforms=platforms))
    allowed |= set(
        compatible_tags(
            python_version=(major, minor),
            interpreter=f"cp{major}{minor}",
            platforms=platforms,
        )
    )
    return bool(wheel_tags & allowed)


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


@pytest.mark.parametrize(
    ("wheel", "expected"),
    [
        ("pkg-1.0-cp312-cp312-manylinux_2_17_aarch64.whl", True),
        ("pkg-1.0-cp39-abi3-manylinux_2_17_aarch64.whl", True),
        ("pkg-1.0-cp312-abi3-manylinux_2_17_aarch64.whl", True),
        ("pkg-1.0-py3-none-any.whl", True),
        ("pkg-1.0-py2.py3-none-any.whl", True),
        ("pkg-1.0-py310-none-any.whl", True),
        ("pkg-1.0-py312-none-any.whl", True),
        ("pkg-1.0-cp312-none-any.whl", True),
        ("pkg-1.0-py3-none-manylinux_2_17_aarch64.whl", True),
        ("pkg-1.0-cp312-cp312-manylinux_2_40_aarch64.whl", True),
        ("pkg-1.0-cp312-cp312-manylinux_2_41_aarch64.whl", False),
        ("pkg-1.0-py313-none-any.whl", False),
        ("pkg-1.0-cp313-none-any.whl", False),
        ("pkg-1.0-cp312t-cp312t-manylinux_2_17_aarch64.whl", False),
        ("pkg-1.0-cp312-cp312-manylinux_2_17_arm64.whl", False),
        ("pkg-1.0-cp312-cp312-manylinux2010_aarch64.whl", False),
        ("pkg-1.0-cp312-cp312-manylinux1_aarch64.whl", False),
        ("pkg-1.0-cp312-cp312-musllinux_1_2_aarch64.whl", False),
        ("pkg-1.0-cp312-cp312-manylinux_2_17_x86_64.whl", False),
        ("pkg-1.0-cp311-cp311-manylinux_2_17_aarch64.whl", False),
        ("pkg-1.0-cp313-abi3-manylinux_2_17_aarch64.whl", False),
        ("pkg-1.0-cp312-cp312-win_amd64.whl", False),
    ],
)
def test_linux_arm64_wheel_tag_matching(wheel: str, expected: bool) -> None:
    assert _is_linux_arm64_wheel(f"https://example.invalid/{wheel}", 3, 12) is expected


def test_eval_marker_operators_and_errors() -> None:
    env = _linux_arm64_env(3, 12, "3.12.16")
    assert _eval_marker("sys_platform == 'linux' and os_name != 'nt'", env) is True
    assert _eval_marker("sys_platform == 'linux' and 'win' not in sys_platform", env) is True
    assert _eval_marker("sys_platform == 'win32' or python_version >= '3.12'", env) is True
    assert _eval_marker("sys_platform in 'linux darwin'", env) is True
    assert _eval_marker("python_version >= '3.12.0'", env) is True
    assert _eval_marker("python_full_version == '3.12.*'", env) is True
    assert _eval_marker("python_version >= '3.13'", env) is False
    # PEP 508 does not define unary `not` (use `!=` or `not in`).
    with pytest.raises(InvalidMarker):
        _eval_marker("sys_platform == 'linux' and not os_name == 'nt'", env)
    with pytest.raises(InvalidMarker):
        _eval_marker("bogus_var == 'foo'", env)


def test_prod_dependencies_have_linux_arm64_wheels(tmp_path: Path) -> None:
    major, minor, full = _dockerfile_python_version()
    env = _linux_arm64_env(major, minor, full)
    # Match uv's highest explicit --python-platform alias (aarch64-manylinux_2_40 <= glibc 2.41).
    max_glibc = (2, 40)

    lock: dict[str, Any] = tomllib.loads((ROOT / "uv.lock").read_text())
    by_name: dict[str, list[dict[str, Any]]] = {}
    for pkg in lock["package"]:
        by_name.setdefault(str(pkg["name"]), []).append(pkg)

    root_extras = _dockerfile_extras(by_name["othor"][0])
    prod: set[str] = set()
    stack: list[tuple[str, tuple[str, ...]]] = [("othor", root_extras)]
    seen: set[tuple[str, tuple[str, ...]]] = set()
    while stack:
        name, extras = stack.pop()
        if (name, extras) in seen:
            continue
        seen.add((name, extras))
        prod.add(name)
        for pkg in by_name.get(name, []):
            if not _pkg_applies(pkg, env):
                continue
            deps: list[dict[str, Any]] = list(pkg.get("dependencies", []))
            opt: dict[str, list[dict[str, Any]]] = pkg.get("optional-dependencies", {})
            for extra in extras:
                deps.extend(opt.get(extra, []))
            for dep in deps:
                if _applies(dep.get("marker"), env):
                    stack.append((str(dep["name"]), tuple(str(e) for e in dep.get("extra", ()))))

    missing: list[str] = []
    for name in sorted(prod - {"othor"}):
        for pkg in by_name[name]:
            if not _pkg_applies(pkg, env):
                continue
            wheels: list[dict[str, Any]] = pkg.get("wheels", [])
            if not any(
                _is_linux_arm64_wheel(str(w["url"]), major, minor, max_glibc=max_glibc)
                for w in wheels
            ):
                missing.append(f"{name}=={pkg.get('version')}")
    assert missing == [], f"Missing linux/arm64 cp{major}{minor}/abi3 wheels: {missing}"

    # Authoritative offline, wheel-only check via uv itself.
    # uv's highest explicit --python-platform alias is aarch64-manylinux_2_40 (<= glibc 2.41).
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
