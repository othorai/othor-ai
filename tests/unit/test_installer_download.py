# SPDX-License-Identifier: Apache-2.0
"""Offline tests for installer download retry behavior."""

import subprocess
from pathlib import Path

import pytest

INSTALLER = Path(__file__).resolve().parents[2] / "install.sh"


@pytest.mark.parametrize(
    ("first_status", "retry_status", "expected_calls", "ipv4"),
    [
        (0, 0, 1, False),
        (28, 0, 2, True),
        (22, 0, 2, False),
        (28, 7, 2, True),
    ],
)
def test_download_retry(first_status, retry_status, expected_calls, ipv4):
    source = INSTALLER.read_text()
    start = source.index("download() {")
    end = source.index("\n}", start) + 2
    helper = source[start:end]

    script = f"""
calls=0
curl() {{
    calls=$((calls + 1))
    printf 'CALL: %s\\n' "$*" >&2
    if [ "$calls" -eq 1 ]; then
        return {first_status}
    fi
    return {retry_status}
}}
{helper}
download --max-time 30 https://example.invalid/file
"""
    result = subprocess.run(
        ["/bin/sh", "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )

    calls = [line for line in result.stderr.splitlines() if line.startswith("CALL:")]

    assert len(calls) == expected_calls
    assert ("-4" in calls[-1].split()) == ipv4
    assert "--connect-timeout 5" in calls[0]
    assert result.returncode == (retry_status if expected_calls == 2 else 0)


def test_download_announcement_precedes_release_lookup():
    source = INSTALLER.read_text()
    announcement = source.index("Downloading Othor AI (5 files)")
    lookup = source.index("VERSION=$(download")
    assert announcement < lookup
