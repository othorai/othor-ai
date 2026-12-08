# SPDX-License-Identifier: Apache-2.0
"""Summary (v0.16 – 0.44) is retired (owner, 3 Dec 2026): it overlapped the Morning Brief, Big
Picture and Discover. Its address stays so old links and emails land: /summary opens Home. The
owner's saved layout (`summary_layout`) is kept, unused, rather than dropped."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

router = APIRouter(include_in_schema=False)


@router.get("/summary")
def summary() -> RedirectResponse:
    return RedirectResponse("/home", 303)
