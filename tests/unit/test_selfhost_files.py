# SPDX-License-Identifier: Apache-2.0
"""The self-host files follow the release (9 Dec 2026: the public example still pinned 0.24.0 at
0.55.1, so a self-host install got a release two months old): the example settings pin this
release's image, and install.sh writes every setting compose.selfhost.yml requires."""

import ast
import os
import re
import subprocess
import tomllib
from pathlib import Path
from typing import Any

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
    """Minimal stdlib-only PEP 508 marker evaluator (avoids importing transitive `packaging`)."""

    def _ver(val: str) -> tuple[int, ...]:
        parts = [p for p in str(val).strip().split(".") if p != ""]
        if not parts or not all(p.isdigit() for p in parts):
            raise AssertionError(f"unsupported version literal in {marker!r}: {val!r}")
        return tuple(int(p) for p in parts)

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not bool(_eval(node.operand))
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(_eval(v) for v in node.values)
            if isinstance(node.op, ast.Or):
                return any(_eval(v) for v in node.values)
        if isinstance(node, ast.Compare):
            left = _eval(node.left)
            for op, comp in zip(node.ops, node.comparators, strict=True):
                right = _eval(comp)
                if isinstance(op, ast.Eq):
                    ok = left == right
                elif isinstance(op, ast.NotEq):
                    ok = left != right
                elif isinstance(op, ast.In):
                    ok = left in right
                elif isinstance(op, ast.NotIn):
                    ok = left not in right
                elif isinstance(op, ast.Lt):
                    ok = _ver(left) < _ver(right)
                elif isinstance(op, ast.LtE):
                    ok = _ver(left) <= _ver(right)
                elif isinstance(op, ast.Gt):
                    ok = _ver(left) > _ver(right)
                elif isinstance(op, ast.GtE):
                    ok = _ver(left) >= _ver(right)
                else:
                    raise AssertionError(f"unsupported marker operator in {marker!r}: {op!r}")
                if not ok:
                    return False
                left = right
            return True
        if isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            raise AssertionError(f"unsupported marker variable in {marker!r}: {node.id!r}")
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        raise AssertionError(f"unsupported marker expression in {marker!r}: {ast.dump(node)}")

    return bool(_eval(ast.parse(marker, mode="eval")))


def _applies(marker: str | None, env: dict[str, str]) -> bool:
    return True if not marker else _eval_marker(marker, env)


def _pkg_applies(pkg: dict[str, Any], env: dict[str, str]) -> bool:
    markers = pkg.get("resolution-markers")
    if not markers:
        return True
    return any(_eval_marker(str(m), env) for m in markers)


def _manylinux_arm64_glibc(tag: str) -> tuple[int, int] | None:
    if tag in ("manylinux1_aarch64", "manylinux1_arm64"):
        return (2, 5)
    if tag in ("manylinux2010_aarch64", "manylinux2010_arm64"):
        return (2, 12)
    if tag in ("manylinux2014_aarch64", "manylinux2014_arm64"):
        return (2, 17)
    match = re.fullmatch(r"manylinux_(\d+)_(\d+)_(?:aarch64|arm64)", tag)
    return (int(match.group(1)), int(match.group(2))) if match else None


def _is_linux_arm64_wheel(
    url: str, major: int, minor: int, *, max_glibc: tuple[int, int] | None = None
) -> bool:
    filename = url.split("#", 1)[0].split("?", 1)[0].rsplit("/", 1)[-1]
    if not filename.endswith(".whl"):
        return False
    parts = filename[:-4].split("-")
    if len(parts) < 5:
        return False
    py_tags = set(parts[-3].split("."))
    abi_tags = set(parts[-2].split("."))
    plat_tags = parts[-1].split(".")

    if plat_tags == ["any"] and abi_tags == {"none"}:
        return f"py{major}" in py_tags or f"py{major}{minor}" in py_tags

    glibc_reqs = [g for tag in plat_tags if (g := _manylinux_arm64_glibc(tag)) is not None]
    if not glibc_reqs:
        return False
    if max_glibc is not None and min(glibc_reqs) > max_glibc:
        return False

    if f"cp{major}{minor}" in py_tags and (f"cp{major}{minor}" in abi_tags or "abi3" in abi_tags):
        return True
    if f"py{major}" in py_tags and ("abi3" in abi_tags or "none" in abi_tags):
        return True
    if "abi3" in abi_tags:
        for tag in py_tags:
            match = re.fullmatch(rf"cp{major}(\d+)", tag)
            if match and int(match.group(1)) <= minor:
                return True
    return False


def test_dockerfile_and_css_support_arm64() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert re.search(r"^\s*ARG\s+TARGETARCH\b", dockerfile, re.M)
    assert re.search(r"build_css\.py\s+--platform\s+\"linux-.*TARGETARCH.*arm64", dockerfile)

    build_css = (ROOT / "scripts/build_css.py").read_text()
    assert re.search(r'"linux-arm64":\s*"[0-9a-f]{64}"', build_css), (
        "scripts/build_css.py must pin a 64-hex SHA-256 for linux-arm64"
    )
    assert '"aarch64": "arm64"' in build_css


@pytest.mark.parametrize(
    ("wheel", "expected"),
    [
        ("pkg-1.0-cp312-cp312-manylinux_2_17_aarch64.whl", True),
        ("pkg-1.0-cp39-abi3-manylinux_2_17_aarch64.whl", True),
        ("pkg-1.0-py3-none-any.whl", True),
        ("pkg-1.0-py2.py3-none-any.whl", True),
        ("pkg-1.0-py312-none-any.whl", True),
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
    assert _eval_marker("sys_platform == 'linux' and not os_name == 'nt'", env) is True
    assert _eval_marker("sys_platform == 'win32' or python_version >= '3.12'", env) is True
    assert _eval_marker("sys_platform in 'linux darwin'", env) is True
    assert _eval_marker("python_version >= '3.13'", env) is False
    with pytest.raises(AssertionError, match="unsupported marker variable"):
        _eval_marker("extra == 'foo'", env)


def test_prod_dependencies_have_linux_arm64_wheels() -> None:
    major, minor, full = _dockerfile_python_version()
    env = _linux_arm64_env(major, minor, full)
    # Debian Trixie (python:3.12.16-slim) ships glibc 2.41.
    max_glibc = (2, 41)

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
