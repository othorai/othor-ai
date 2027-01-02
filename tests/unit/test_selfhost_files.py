# SPDX-License-Identifier: Apache-2.0
"""The self-host files follow the release (9 Dec 2026: the public example still pinned 0.24.0 at
0.55.1, so a self-host install got a release two months old): the example settings pin this
release's image, and install.sh writes every setting compose.selfhost.yml requires."""

import os
import re
import shutil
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
    ("existing_env", "args", "expect_domain", "expect_local_mail", "expect_cert_note", "warning"),
    [
        (
            "OTHOR_DOMAIN=bi.example.org\nCADDYFILE=Caddyfile\n"
            "OTHOR_SMTP_URL=smtp://mail.example.org:587\n",
            ["--local"],
            "bi.example.org",
            False,
            False,
            "Warning: .env is configured for server mode, not local mode",
        ),
        (
            "OTHOR_DOMAIN=internal.example.org\nCADDYFILE=Caddyfile.internal\n"
            "OTHOR_SMTP_URL=smtp://mail.example.org:587\n",
            ["--local"],
            "internal.example.org",
            False,
            False,
            "Warning: .env is configured for server mode, not local mode",
        ),
        (
            "OTHOR_DOMAIN=othor.localhost\nCADDYFILE=Caddyfile.internal\n"
            "OTHOR_SMTP_URL=smtp://mailpit:1025\nCOMPOSE_PROFILES=local\n",
            ["--domain", "bi.example.org", "--smtp", "smtp://mail.example.org:587"],
            "othor.localhost",
            True,
            True,
            "Warning: .env is configured for local mode, not server mode",
        ),
        (
            "OTHOR_DOMAIN=othor.localhost\nCADDYFILE=Caddyfile.internal\n"
            'OTHOR_SMTP_URL=smtp://mailpit:1025\nCOMPOSE_PROFILES="other, local"\n',
            ["--local"],
            "othor.localhost",
            True,
            True,
            None,
        ),
        (
            "OTHOR_DOMAIN=bi.example.org\nCADDYFILE=Caddyfile\n"
            "OTHOR_SMTP_URL=smtp://mail.example.org:587\n",
            ["--domain", "bi.example.org", "--smtp", "smtp://mail.example.org:587"],
            "bi.example.org",
            False,
            False,
            None,
        ),
        (
            None,
            ["--local"],
            "othor.localhost",
            True,
            True,
            None,
        ),
        (
            None,
            ["--domain", "bi.example.org", "--smtp", "smtp://mail.example.org:587"],
            "bi.example.org",
            False,
            False,
            None,
        ),
    ],
)
def test_installer_instructions_match_effective_env(
    tmp_path: Path,
    existing_env: str | None,
    args: list[str],
    expect_domain: str,
    expect_local_mail: bool,
    expect_cert_note: bool,
    warning: str | None,
) -> None:
    """#463: a retained .env keeps its mode, so final instructions and warnings follow .env."""
    sh = shutil.which("sh") or "/bin/sh"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  "compose version --short") echo "2.30.0" ;;\n'
        '  "version --format "*) echo "27.0.0" ;;\n'
        "  *) exit 0 ;;\n"
        "esac\n",
        encoding="utf-8",
        newline="\n",
    )
    curl = bin_dir / "curl"
    curl.write_text(
        "#!/bin/sh\n"
        'out=""\nurl=""\n'
        "while [ $# -gt 0 ]; do\n"
        '  case "$1" in\n'
        '    -o) out="$2"; shift ;;\n'
        '    http*) url="$1" ;;\n'
        "  esac\n"
        "  shift\n"
        "done\n"
        'case "$url" in\n'
        "  */tar.gz/*) exit 1 ;;\n"
        '  *) f=$(printf "%s" "$url" | sed "s|.*/v[^/]*/||"); cp "$INSTALL_SOURCE/$f" "$out" ;;\n'
        "esac\n",
        encoding="utf-8",
        newline="\n",
    )
    docker.chmod(0o755)
    curl.chmod(0o755)
    script = tmp_path / "install.sh"
    script.write_bytes((ROOT / "install.sh").read_bytes().replace(b"\r\n", b"\n"))
    target = tmp_path / "app"
    if existing_env is not None:
        target.mkdir()
        (target / ".env").write_text(existing_env, encoding="utf-8", newline="\n")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "INSTALL_SOURCE": ROOT.as_posix(),
        "OTHOR_TARBALL": "http://example.invalid/tar.gz/release",
        "OTHOR_RAW": "http://example.invalid",
    }
    result = subprocess.run(
        [sh, str(script), *args, "--dir", target.as_posix(), "--version", _version()],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert f"https://{expect_domain}" in result.stdout
    assert ("http://localhost:8025" in result.stdout) is expect_local_mail
    assert ("Caddy's own, made for this computer." in result.stdout) is expect_cert_note
    if warning is None:
        assert "Warning: .env is configured for " not in result.stdout
    else:
        assert warning in result.stdout
    if existing_env is not None:
        for line in existing_env.splitlines():
            assert line in (target / ".env").read_text(encoding="utf-8")


def test_installer_macos_cert_trust_uses_active_mode() -> None:
    """#463: macOS local CA trust runs only for active local mode with Caddyfile.internal."""
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert (
        'if [ "$ACTIVE_MODE" = local ] && [ "$INTERNAL_CERT" = 1 ] && [ "$(uname -s)" = Darwin ]'
        in script
    )
