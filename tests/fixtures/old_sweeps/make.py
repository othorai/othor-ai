# SPDX-License-Identifier: Apache-2.0
"""Write what the code first on the path makes of `world.py`'s Sweep, as canonical JSON:
`PYTHONPATH=<an older commit's tree> python tests/fixtures/old_sweeps/make.py <out.json>`;
`--goals` makes the world with its goal (#152, world.py), `--directions` with its numbers'
good directions (0.40)."""

import importlib.util
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("old_sweeps_world", here / "world.py")
assert spec is not None and spec.loader is not None
world = importlib.util.module_from_spec(spec)
spec.loader.exec_module(world)

from othor.ontology.compiler.api import canonical  # noqa: E402

flags = sys.argv[2:]
made = world.sweep({}, goals="--goals" in flags, directions="--directions" in flags)
Path(sys.argv[1]).write_text(canonical(made) + "\n")
