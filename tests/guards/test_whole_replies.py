# SPDX-License-Identifier: Apache-2.0
"""Whole replies (Chat 2.0, M43.2; #208): no character slice on model text in the chat. A
reply that runs long is cut by `othor.chat.text.whole` at its last full sentence."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = [*sorted((ROOT / "othor" / "chat").glob("*.py")), ROOT / "othor" / "home" / "changes.py"]
# a slice on what a model returned: out.get(...)[:N], out["x"][:N], d.get("text")…[:N]
MODEL_SLICE = re.compile(
    r"(\bout|\bgot\.output|\bd|\braw|\brec|\(out or \{\}\))(\.get\(|\[)"
    r"[^\n]*?\)?\s*(\.strip\(\))?\s*\[:\s*\d+\s*\]"
)


def test_no_character_slice_on_model_text() -> None:
    bad = []
    for f in FILES:
        for n, line in enumerate(f.read_text().splitlines(), start=1):
            if MODEL_SLICE.search(line):
                bad.append(f"{f.relative_to(ROOT)}:{n}: {line.strip()}")
    assert not bad, "model text sliced by characters (use othor.chat.text.whole):\n" + "\n".join(
        bad
    )
