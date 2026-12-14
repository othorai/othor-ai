# SPDX-License-Identifier: Apache-2.0
"""A model stand-in for the chat's unit tests: each call returns the next scripted output."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class Got:
    output: Any
    guard: str = "passed"

    @property
    def ok(self) -> bool:
        return self.output is not None


class Scripted:
    def __init__(self, *outs: Any) -> None:
        self.outs = list(outs)
        self.calls: list[tuple[str, str, Any]] = []

    def complete(
        self, company_id: Any, prompt: str, version: str, inputs: Any, history: Any = ()
    ) -> Got:
        self.calls.append((prompt, version, inputs))
        return Got(self.outs.pop(0) if self.outs else None)
