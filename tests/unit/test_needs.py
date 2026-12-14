# SPDX-License-Identifier: Apache-2.0
"""needs_site tells the website plug-in from the empty othor_site/ that `make dev` leaves."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

from tests.needs import installed

NAME = "othor_site_probe"  # a name of our own: the real othor_site may be installed here


@pytest.fixture
def probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, NAME, raising=False)
    importlib.invalidate_caches()
    return tmp_path / NAME


def made(path: Path, *files: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for f in files:
        (path / f).parent.mkdir(parents=True, exist_ok=True)
        (path / f).write_text("")
    importlib.invalidate_caches()


def test_no_folder_is_not_installed(probe: Path) -> None:
    assert not installed(NAME)


@pytest.mark.parametrize(
    "files",
    [
        (),  # what Docker's bind mount leaves
        ("static/site/css/site.ab12cd34.css",),  # after the css service has built into it
    ],
)
def test_a_folder_without_code_is_not_installed(probe: Path, files: tuple[str, ...]) -> None:
    made(probe, *files)
    assert not installed(NAME)


@pytest.mark.parametrize(
    "files",
    [
        ("__init__.py",),  # a regular package
        ("plugin.py", "static/site/css/site.ab12cd34.css"),  # a namespace package with code
    ],
)
def test_a_package_with_code_is_installed(probe: Path, files: tuple[str, ...]) -> None:
    made(probe, *files)
    assert installed(NAME)
