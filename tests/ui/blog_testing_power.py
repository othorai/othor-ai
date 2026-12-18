# SPDX-License-Identifier: Apache-2.0
"""How small a step the step check finds: the numbers behind Figure 4 of the long read "Testing an
analyst: planted signals, clean twins and a synthetic company" (20 Dec 2026).

    PYTHONPATH=. .venv/bin/python tests/ui/blog_testing_power.py

The product's own step check (othor.engine.detectors.changepoint.run, the version that runs today)
on planted series built the way tests/detectors/test_changepoint.py builds them: 52 weeks of a
stock in rupees (₹58 L, noise ₹3 L), with no carry-over or with strong carry-over (φ 0.6), a step
of k noise-widths added for the last 11 weeks. Found = p < 0.01 and the step placed within a week
of the planted week. 200 seeded series a cell (1,000 for k = 0); k = 0 is the clean twin: there
any p < 0.01, wherever the split, is a false alarm. No model.
Writes tests/ui/blog_testing_power.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from othor.engine.detectors.changepoint import VERSION, run
from tests.detectors.synth import context, points, spec, weeks

W = weeks(52)
SIZES = (0, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6)
PHIS = (0.0, 0.6)
N = 200
N_CLEAN = 1000  # the clean twins: as many as the gate in tests/detectors/test_changepoint.py
SD = 300_000
OUT = Path(__file__).with_suffix(".json")


def _ar(seed: int, phi: float) -> np.ndarray:
    rng = np.random.default_rng(seed)
    e = rng.normal(0, np.sqrt(1 - phi**2), 102)
    x = np.zeros(102)
    x[0] = rng.normal()
    for i in range(1, 102):
        x[i] = phi * x[i - 1] + e[i]
    return x[50:]


def _found(x: np.ndarray, at: int, anywhere: bool = False) -> bool:
    sp = spec(rec={"kind": "snapshot", "unit": "inr", "agg": "sum"})
    (r,), _ = run(context(sp, points("rec", "week", W, x)))
    if r.p_value is None or float(r.p_value) >= 0.01:
        return False
    if anywhere:
        return True
    return r.window[0] in (W[at - 1], W[at], W[at + 1] if at + 1 < len(W) else W[at])


def main() -> None:
    at = len(W) - 11
    rows = []
    for phi in PHIS:
        for k in SIZES:
            hits, n = 0, (N_CLEAN if k == 0 else N)
            for s in range(n):
                seed = 900_000 + s if k == 0 else 500_000 + int(phi * 10) * 10_000 + s
                x = 5_800_000 + SD * _ar(seed, phi)
                x[at:] += k * SD
                hits += _found(x, at, anywhere=k == 0)
            rows.append({"phi": phi, "step_sds": k, "found": hits, "of": n})
            print(phi, k, hits)
    OUT.write_text(json.dumps({"version": VERSION, "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
