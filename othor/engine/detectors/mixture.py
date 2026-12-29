# SPDX-License-Identifier: Apache-2.0
"""A two-component Gaussian mixture by EM, against one component, chosen by BIC. Written for Othor
AI in numpy; deterministic (fixed starts, fixed iterations, no RNG). One start (the 25th/75th
percentiles) as made for bimodal average version 1; from version 2 (#427, 18 Dec 2026) EM runs from
each of a fixed grid of quantile pairs and keeps the lowest BIC, since one start can settle on a
worse local optimum (66/34 for a 75/25 split)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

ITERATIONS = 200
TOL = 1e-10


@dataclass(frozen=True)
class Fit:
    k: int
    weights: tuple[float, ...]
    means: tuple[float, ...]
    sds: tuple[float, ...]
    bic: float


def _logpdf(x: np.ndarray, m: float, s: float) -> np.ndarray:
    out: np.ndarray = -0.5 * np.log(2 * np.pi * s * s) - (x - m) ** 2 / (2 * s * s)
    return out


def one(x: np.ndarray) -> Fit:
    m, s = float(np.mean(x)), max(float(np.std(x)), 1e-9)
    ll = float(np.sum(_logpdf(x, m, s)))
    return Fit(1, (1.0,), (m,), (s,), -2 * ll + 2 * np.log(len(x)))


def _em(x: np.ndarray, m0: np.ndarray) -> Fit:
    n = len(x)
    m = np.asarray(m0, dtype=float)
    s = np.array([max(float(np.std(x)), 1e-9)] * 2)
    w = np.array([0.5, 0.5])
    prev = -np.inf
    ll = prev
    for _ in range(ITERATIONS):
        lp = np.stack([np.log(w[j]) + _logpdf(x, m[j], s[j]) for j in range(2)])
        top = lp.max(axis=0)
        r = np.exp(lp - top)
        tot = r.sum(axis=0)
        ll = float(np.sum(top + np.log(tot)))
        r /= tot
        nk = r.sum(axis=1) + 1e-12
        w = nk / n
        m = (r @ x) / nk
        s = np.sqrt(np.maximum((r * (x[None, :] - m[:, None]) ** 2).sum(axis=1) / nk, 1e-12))
        if ll - prev < TOL:
            break
        prev = ll
    order = np.argsort(m)
    return Fit(
        2,
        tuple(float(v) for v in w[order]),
        tuple(float(v) for v in m[order]),
        tuple(float(v) for v in s[order]),
        -2 * ll + 5 * np.log(n),
    )


def two(x: np.ndarray, starts: tuple[tuple[float, float], ...] | None = None) -> Fit:
    """Two components by EM. `starts`: quantile pairs to start from, the lowest BIC kept (the
    first on a tie); none: the 25th/75th percentiles only (version 1)."""
    if not starts:
        return _em(x, np.array([np.quantile(x, 0.25), np.quantile(x, 0.75)]))
    fits = [_em(x, np.array([np.quantile(x, lo), np.quantile(x, hi)])) for lo, hi in starts]
    return min(fits, key=lambda f: f.bic)


def best(x: np.ndarray, starts: tuple[tuple[float, float], ...] | None = None) -> tuple[Fit, Fit]:
    """(the chosen fit, the other)."""
    a, b = one(x), two(x, starts)
    return (b, a) if b.bic < a.bic else (a, b)
