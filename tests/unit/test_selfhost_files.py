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


def test_the_installer_survives_curl_pipe_sh() -> None:
    """`curl … | sh` (9 Dec 2026, live 0.55.2): `docker compose exec` read the rest of the script
    from stdin, so the install ended without its last lines (the address to open). The script runs
    from main on its last line, and every docker compose call reads /dev/null."""
    script = (ROOT / "install.sh").read_text()
    assert script.rstrip().endswith('main "$@"')
    for line in script.splitlines():
        if "docker compose" in line and any(w in line for w in (" exec ", " up ", " pull ")):
            assert "</dev/null" in line, line


@pytest.mark.parametrize(
    "folder",
    [
        "othor",
        "Othor AI",
        "Sara's Othor",
        'Othor "local"',
        "Othor (local)",
        "Othor $QUOTE_TEST",
        "Othor; false",
        "Othor `false`",
        r"Othor\local",
    ],
)
def test_installer_stop_command_preserves_directory(tmp_path: Path, folder: str) -> None:
    """#462: the printed command can be pasted into sh, from outside the install folder."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(
        """#!/bin/sh
case "$*" in
    'compose version --short') printf '2.24.0\n' ;;
    'compose -f compose.selfhost.yml down') printf '%s\n' "$PWD" > "$STOP_LOG" ;;
esac
""",
        encoding="utf-8",
    )
    curl = bin_dir / "curl"
    curl.write_text(
        """#!/bin/sh
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o) output="$2"; shift ;;
        https://*) url="$1" ;;
    esac
    shift
done
case "$url" in
    */tar.gz/*) exit 1 ;;
esac
file=${url#*/v$INSTALL_VERSION/}
cp "$INSTALL_SOURCE/$file" "$output"
""",
        encoding="utf-8",
    )
    docker.chmod(0o700)
    curl.chmod(0o700)
    target = tmp_path / folder
    target.mkdir()
    (target / ".env").write_text("OTHOR_DOMAIN=othor.example.com\n", encoding="utf-8")
    log = tmp_path / "stop.log"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "INSTALL_SOURCE": str(ROOT),
        "INSTALL_VERSION": _version(),
        "OTHOR_RAW": "https://example.invalid/othor",
        "OTHOR_TARBALL": "https://example.invalid/tar.gz/release",
        "STOP_LOG": str(log),
        "QUOTE_TEST": "expanded",
    }
    install = subprocess.run(
        [
            "/bin/sh",
            str(ROOT / "install.sh"),
            "--dir",
            str(target),
            "--version",
            _version(),
            "--domain",
            "othor.example.com",
            "--smtp",
            "smtp://mail.example.com:587",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    command = next(
        line.removeprefix("  Stop      ")
        for line in install.stdout.splitlines()
        if line.startswith("  Stop      ")
    )
    stop = subprocess.run(
        ["/bin/sh", "-c", command],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert stop.returncode == 0, stop.stderr
    assert log.read_text(encoding="utf-8").strip() == str(target)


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
