# SPDX-License-Identifier: Apache-2.0
"""#241: the image runs on arm64 as well as amd64. Every pinned dependency that ships a compiled
Linux wheel must ship the arm64 one too, or `uv sync` in the image would build it from source
(slow, and needing a compiler the slim image doesn't have). Pure-Python wheels and `py3-none-any`
packages run anywhere and need nothing.

Read from uv.lock: a wheel's platform is in its name (`…-manylinux2014_aarch64.whl`)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _linux_wheels(block: str) -> list[str]:
    names = re.findall(r"(?:^|/)([^/\s\"]+\.whl)", block)
    return [n for n in names if "manylinux" in n or "musllinux" in n]


def _arm64(name: str) -> bool:
    return "aarch64" in name or "arm64" in name


def test_every_compiled_dependency_has_an_arm64_linux_wheel() -> None:
    lock = (ROOT / "uv.lock").read_text()
    missing = []
    for block in re.split(r"\n\[\[package\]\]\n", lock):
        m = re.match(r'name = "([^"]+)"\nversion = "([^"]+)"', block)
        if m is None:
            continue
        linux = _linux_wheels(block)
        if linux and not any(_arm64(w) for w in linux):
            missing.append(f"{m.group(1)}=={m.group(2)}")
    assert not missing, f"no arm64 Linux wheel (the arm64 image would build from source): {missing}"


def test_the_arm64_check_sees_a_missing_wheel() -> None:
    """Prove the check is live: a package with only an x86-64 Linux wheel is caught."""
    block = (
        'name = "example"\nversion = "1.0"\n'
        "wheels = [\n"
        '    { url = "https://files.pythonhosted.org/packages/aa/bb/'
        'example-1.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl" },\n'
        "]\n"
    )
    linux = _linux_wheels(block)
    assert linux and not any(_arm64(w) for w in linux)
    block += '    { url = "https://x/example-1.0-cp312-cp312-manylinux_2_27_aarch64.whl" },\n'
    assert any(_arm64(w) for w in _linux_wheels(block))
