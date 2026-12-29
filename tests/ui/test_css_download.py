# SPDX-License-Identifier: Apache-2.0
"""Offline regression tests for transient Tailwind binary download failures."""

from __future__ import annotations

import hashlib
import socket
import time
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest

from tests.ui.css_build import build_css_module

bc = build_css_module()
PLAT = "linux-x64"
BINARY = b"mock Tailwind binary"


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(bc, "CACHE", tmp_path)
    monkeypatch.setitem(bc.SHA256, PLAT, hashlib.sha256(BINARY).hexdigest())
    delays = []
    monkeypatch.setattr(time, "sleep", delays.append)
    return tmp_path, delays


def simulated_download(monkeypatch, *outcomes):
    calls = []
    remaining = iter(outcomes)

    def fetch(url, *, timeout):
        calls.append((url, timeout))
        result = next(remaining)
        if isinstance(result, Exception):
            raise result
        return BytesIO(result)

    monkeypatch.setattr(bc.urllib.request, "urlopen", fetch)
    return calls


def test_dns_failure_then_success(cache, monkeypatch, capsys):
    path, delays = cache
    calls = simulated_download(
        monkeypatch, URLError(socket.gaierror(-2, "Name or service not known")), BINARY
    )
    binary = bc.cli(PLAT)
    assert binary.parent == path and binary.read_bytes() == BINARY
    assert len(calls) == 2 and delays == [1]
    assert "retrying in 1s" in capsys.readouterr().err


def test_repeated_failures_are_bounded(cache, monkeypatch):
    path, delays = cache
    calls = simulated_download(
        monkeypatch, URLError("offline"), TimeoutError(), URLError("offline")
    )
    with pytest.raises(SystemExit, match="Check network/DNS"):
        bc.cli(PLAT)
    assert len(calls) == 3 and delays == [1, 2]
    assert not list(path.iterdir())


def test_http_503_retries(cache, monkeypatch):
    _, delays = cache
    calls = simulated_download(
        monkeypatch, HTTPError("https://example.test", 503, "unavailable", {}, None), BINARY
    )
    assert bc.cli(PLAT).read_bytes() == BINARY
    assert len(calls) == 2 and delays == [1]


def test_permanent_http_failure_does_not_retry(cache, monkeypatch):
    path, delays = cache
    calls = simulated_download(
        monkeypatch, HTTPError("https://example.test", 404, "not found", {}, None)
    )
    with pytest.raises(SystemExit, match="404"):
        bc.cli(PLAT)
    assert len(calls) == 1 and delays == []
    assert not list(path.iterdir())


def test_checksum_failure_remains_fail_closed(cache, monkeypatch):
    path, delays = cache
    calls = simulated_download(monkeypatch, b"tampered")
    with pytest.raises(SystemExit, match="checksum mismatch"):
        bc.cli(PLAT)
    assert len(calls) == 1 and delays == []
    assert not list(path.iterdir())


def test_verified_cache_needs_no_network(cache, monkeypatch):
    _, delays = cache
    calls = simulated_download(monkeypatch, BINARY)
    first = bc.cli(PLAT)
    assert bc.cli(PLAT) == first
    assert len(calls) == 1 and not delays
