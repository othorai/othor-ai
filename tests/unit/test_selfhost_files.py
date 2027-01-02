# SPDX-License-Identifier: Apache-2.0
"""The self-host files follow the release (9 Dec 2026: the public example still pinned 0.24.0 at
0.55.1, so a self-host install got a release two months old): the example settings pin this
release's image, and install.sh writes every setting compose.selfhost.yml requires."""

import os
import re
import subprocess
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


@pytest.mark.parametrize(
    "version", ["1..2", "1.2", "...", "1.2.3.4", ".1.2", "1.2.", "v1.2.3", "10.20.3"]
)
def test_installer_checks_version_before_download(tmp_path: Path, version: str) -> None:
    for name, command in (("docker", "echo 2.30.0"), ("curl", "touch ../downloaded; exit 1")):
        stub = tmp_path / name
        stub.write_text(f"#!/bin/sh\n{command}\n")
        stub.chmod(0o755)
    result = subprocess.run(
        ["/bin/sh", str(ROOT / "install.sh"), "--local", "--dir", "app", "--version", version],
        cwd=tmp_path,
        env={"PATH": f"{tmp_path}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=10,
    )
    if version == "10.20.3":
        assert (tmp_path / "downloaded").exists()
    else:
        assert result.returncode != 0
        assert "the version is X.Y.Z" in result.stderr
        assert not (tmp_path / "app").exists()
