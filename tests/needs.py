# SPDX-License-Identifier: Apache-2.0
"""Skip markers for tests that need a private plug-in (M20.5). The public repository holds the
open core only; a test of the othor.ai website (request access, /ips, the legal pages) runs here
and skips there, with the reason."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def installed(name: str) -> bool:
    """The package is there with code in it. `make dev` bind-mounts ./othor_site, so Docker
    leaves an empty othor_site/ in a public clone (the css service even builds CSS into it), and
    find_spec takes any folder for a namespace package: the website's tests then ran without the
    website, and failed."""
    spec = importlib.util.find_spec(name)
    if spec is None:
        return False
    if spec.origin is not None:  # a regular package: its __init__.py
        return True
    return any(any(Path(p).glob("*.py")) for p in spec.submodule_search_locations or ())


HAS_SITE = installed("othor_site")
needs_site = pytest.mark.skipif(
    not HAS_SITE,
    reason="tests the othor.ai website plug-in, which isn't in the open core",
)
