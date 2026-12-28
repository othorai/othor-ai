# SPDX-License-Identifier: Apache-2.0
"""Where a page may send the reader back to."""

from __future__ import annotations

from typing import Any


def is_local(to: Any) -> bool:
    """A path on this site: never another host. A browser reads "//host", "/\\host" and a path
    with a tab or newline in it as another site's address."""
    s = str(to or "")
    return (
        s.startswith("/")
        and not s.startswith("//")
        and "\\" not in s
        and all(ord(c) >= 32 for c in s)
    )
