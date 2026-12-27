# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import pytest

from othor.core.paths import is_local


@pytest.mark.parametrize("to", ["/", "/home?tab=1", "/sources?panel=manage&s=1"])
def test_a_path_here(to: str) -> None:
    assert is_local(to)


@pytest.mark.parametrize(
    "to",
    ["", None, "//evil.example", "/\\evil.example", "/\t/evil.example", "https://evil.example"],
)
def test_never_another_site(to: object) -> None:
    assert not is_local(to)
