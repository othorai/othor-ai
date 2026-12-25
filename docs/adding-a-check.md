# Adding a check

Every night Othor AI runs 11 statistical checks on a company's numbers. This guide shows what a
check is, how it is written, how it is tested, and what has to hold so that `othor replay` can
reproduce a night byte for byte. It ends with a small worked check that you build and test
yourself.

It is for someone who can read Python and has Othor AI running from source (see
[CONTRIBUTING.md](../CONTRIBUTING.md)). You do not need to know statistics beyond "a p-value says
how surprising a result would be if nothing had changed".

The 11 checks live in 9 modules of `othor/engine/detectors/`, because `distributions.py` holds
two and `pairs.py` holds two:

| Module | Checks |
|---|---|
| `changepoint.py` | `changepoint` |
| `concentration.py` | `concentration` |
| `cross_source.py` | `cross_source` |
| `distributions.py` | `bimodal_average`, `process_artefact` |
| `forecast_breach.py` | `forecast_breach` |
| `missing_records.py` | `missing_records` |
| `net_hiding_gross.py` | `net_hiding_gross` |
| `pairs.py` | `broken_relationship`, `lead_lag` |
| `rising_variance.py` | `rising_variance` |

`dip.py` and `mixture.py` are helpers for `bimodal_average`, and `common.py` and `base.py` are
shared code, so none of those four registers a check.

**A new core check changes what every company's night reports,** so the maintainers decide
whether one is wanted. Open an issue first. The example in this guide is deliberately not a core
check: it lives under `tests/` and changes no run. Part 8 lists what turning one into a core
check involves.

## 1. What a check is

A check is one function that takes the night's `Context` and returns a list of `Result` values
and a `Coverage`:

```python
Detector = Callable[[Context], tuple[list[Result], Coverage | None]]
```

It is registered by describing it with a `Spec`:

```python
register(Spec(NAME, VERSION, "Label", run, needs=("entity",)))
```

Importing `othor.engine.detectors` imports every module, and each one registers itself in
`REGISTRY`, in the order of that package's `__init__.py`. The engine's `detect.run` then calls
every registered check in turn.

A check is a **pure function** of the run's series, its probes, the spec's detector settings and
a seed. It never reads a data source, the clock or a model. That is what lets replay run it
again later and get the same answer (part 5).

## 2. What a check reads

`Context` (in `base.py`) gives a check:

| Field | What it is |
|---|---|
| `spec` | the compiled Business Model: metrics, breakdowns, detector settings |
| `spec_hash`, `run_date` | which spec, and the date the run is for |
| `series` | a `SeriesIndex` of the run's points |
| `probes` | extra measurements the run took for checks that need them |
| `holds`, `forecasts`, `run_inputs` | the owner's snoozes and mutes, forecasts of record, plug-in inputs |
| `versions` | the check versions this run was made with (part 5) |

Useful calls:

- `ctx.active_metrics()` lists the metrics in the spec's own order.
- `ctx.series.get(metric, grain, breakdown, value)` returns one `Series`, or `None`.
  `ctx.series.values_of(metric, grain, breakdown)` returns every value of a breakdown, sorted.
  `grain` is `"week"`, `"month"` or `"day"`.
- A `Series` has `periods` (dates) and `values` (a numpy array, `NaN` where a value is missing).
  The index only holds points that are complete and not stale, so a check never sees a half-read
  week.
- `ctx.config(NAME)` returns the settings for your check from `spec["detectors"]`. Defaults live
  in `DETECTOR_DEFAULTS` in `othor/ontology/compiler/build.py`. Read every setting with a default
  (`cfg.get("weeks", 12)`), so a spec that does not mention your check still works.
- `othor/engine/detectors/common.py` has helpers the existing checks share: `unit`,
  `is_snapshot`, `family`, `config_num`, `at_stake` and more.

## 3. What a check returns

One `Result` is one test of one thing (one series, one pair, or one set of entities). These are
the fields that matter:

| Field | Meaning |
|---|---|
| `detector`, `version` | your check's name, and the version of its rules |
| `series`, `metric`, `breakdown`, `breakdown_value`, `window` | what was tested and over which dates |
| `statistic`, `p_value`, `effect` | the test statistic, how surprising it is, and how big the change is |
| `strong` | the check's own judgement that the effect is large |
| `direction` | `up`, `down` or `none` |
| `money`, `money_basis` | the rupees at stake, and the arithmetic in words |
| `slots`, `evidence` | computed values (up to 50 evidence rows) that the finding's words and chart are built from |
| `eligible`, `reason` | `eligible=False` with a `reason` says the check could not test this |
| `state_hint` | `measured`, `assessed`, `not_determinable` or `needs_confirmation` |
| `params`, `family`, `entities`, `reasons` | settings used, the family that de-duplicates, who is involved, possible causes |

The engine fills in `q_value` and `passed` later; a check does not.

`Coverage(detector, status, checked, eligible_total, unit, needs, notes)` says what the check
covered tonight, or why it could not run (`status` is `ran`, `partly` or `could_not_run`). Return
`None` instead of a `Coverage` only if there is nothing to say; the engine then leaves no trace.

Words are never written by a check. The text of a finding is filled in from `slots` and the other
computed fields, so every number a person reads was computed by code. Part 8 says where the words
live.

## 4. What happens to a result: the gates

`detect.run` (in `othor/engine/detect.py`) turns results into findings. A result that does not
become a finding keeps the first reason that stopped it, in this order:

1. **Not eligible.** The check set `eligible=False`.
2. **No signal.** The raw p-value is 0.01 or more.
3. **Below materiality.** There is no money, or it is under the floor
   (`materiality_inr`, 500000 unless the spec says otherwise). A check that finds a real effect
   but sets no `money` is stopped here, so set `money` wherever a rupee amount makes sense. The
   one exception is a step from zero whose money cannot be sized: the check sets
   `slots["money_unsized"] = True` and the result is reported saying so. (A plug-in's pool can
   also be registered without this gate.)
4. **Not significant after FDR.** The engine runs a Benjamini-Hochberg correction over all the
   night's tests in a pool and writes each result's `q_value`; a finding must have q at or below
   `fdr_q` (0.01 unless the spec says otherwise). A finding that was already open stays open
   while q is at most 0.05.
5. **Suppressed.** The result falls in a known pattern (a shutdown, a festival).
6. **Also seen as another finding.** One finding is kept per detector, family and window.

Two more rules decide how a finding reads:

- **State and confidence** come from `detect.state`, starting from the check's `state_hint`.
  `measured` is kept only if the result is not built on reconstructed points and was not capped
  (a value mostly allocated by rule is capped). `needs_confirmation` passes through as it is, and
  `not_determinable` stays so while some possible reason is still open. Otherwise the state is
  `assessed`, with confidence `high` when `strong` is true and q is under 0.001, and `medium`
  otherwise.
- **`strong` is the check's own call.** For example, `concentration` sets it when the top names'
  share rose by at least ten points.

The correction in step 4 is why a check should report a raw p-value honestly and never try to
decide significance itself.

## 5. Replay: the same inputs, the same bytes

`othor replay <run_id>` runs a night again from its stored inputs and compares the canonical JSON
of the result with what was stored. CI fails if they differ. A check keeps its part of that
promise by following these rules.

**Write numbers as strings, not floats.** Use `dec(value, places)` for any number in a result and
`pval(p)` for a p-value (12 places, floor 1e-12). A float that reaches a result raises
`TypeError: a float reached a detector result: use dec()`, so a slip fails loudly.

**Use no clock, network or source.** Take the date from `ctx.run_date`.

**Be deterministic in order.** Anything you iterate over must have a stable order: use
`ctx.active_metrics()` and `values_of`, which are sorted, and sort anything else with a
tie-break (`concentration.py` ranks names with `(-size, name)`).

**Seed random numbers from the context.** If a check needs randomness (`lead_lag` shuffles
series, `bimodal_average` draws random numbers for its test), use `ctx.rng(key)`. It is seeded from
`sha256(spec hash | run date | key)` and never from the run id, so two runs on the same inputs
draw the same numbers. Give each use its own key (`"...|spread"`).

**Version a check when its behaviour changes.** Every result carries `version`. A new run writes
the versions of the checks in `VERSIONED` (`othor/engine/sweep.py`) into its context; an old run
names the versions it was made with and replays with those, through `ctx.version(NAME, VERSION)`.
So when you change what a check computes:

1. bump `VERSION` and keep the old behaviour in the code, chosen by `ctx.version(NAME, VERSION)`;
2. make sure the check's name is in `VERSIONED`;
3. if it was not in `VERSIONED` before, also add its **first** version to `FIRST_KEPT` in the same
   file. Runs sealed before that already name versions, but not this check's, so without the
   entry `ctx.version` would hand them the new rules.

`tests/unit/engine/test_old_sweeps_replay.py` keeps runs written by older code (in
`tests/fixtures/old_sweeps`) and requires that today's code still reproduces them.

**A brand-new core check changes old runs unless it stands aside for them.** The inside pool
shares one test count (`params["tests"]` on every result) and every q-value depends on it, so a
new check's tests change results that were already sealed. On the old-sweeps fixture, with an
extra check registered:

| Old run replayed with | Result |
|---|---|
| the extra check, unguarded | 6 tests instead of 5; the results hash no longer matches |
| the extra check, guarded as below | the new check returns nothing, 5 tests; the hash matches |
| the guard, and the check added to `FIRST_KEPT` | the check runs on the old run; the hash no longer matches |

The guard makes the check do nothing for a run whose context does not name it:

```python
def run(ctx):
    if ctx.versions and NAME not in ctx.versions:
        return [], None  # a run made before this check existed
    ...
```

A new run must name the check, so add it to `VERSIONED`, and do **not** add it to `FIRST_KEPT`
(that would name it on old runs too and defeat the guard). Agree the shape with the maintainers
in your issue before relying on it.

To see replay on a whole night, run `make demo` (see CONTRIBUTING) and then
`docker compose exec -T app othor replay <run_id>`; it prints `replayed: identical`. The test that
keeps this true for every run is `tests/guards/test_replay_identical.py`; it needs the sample
sources, so it runs with `make test` after `make dev`, not with `make test-fast`.

## 6. The worked example

The example is a check called `weekly_drop`. For each weekly rupee number it asks: **is the
latest week much lower than the twelve weeks before it?** It runs a one-sided prediction test
(how surprising is one new week, given the spread of the weeks before it), reports the shortfall
in rupees, and calls the drop strong when it is at least a fifth below the usual level.

To build it, create the two files below in a clone that runs from source, paste each one in
whole, and run the tests (part 7). The check goes in `tests/detectors/example_drop.py`; its tests
go in `tests/detectors/test_example_drop.py` (part 7). When they pass, copy both under a new name
and change the check into your own: a different statistic, a rise instead of a drop, a different
window.

The notes after the code point back to the parts of this guide.

```python
# SPDX-License-Identifier: Apache-2.0
"""The worked example of docs/adding-a-check.md: a check called `weekly_drop`.

It looks at each weekly ₹ number and asks whether the latest week is much lower than the
twelve weeks before it. It is a teaching check: it lives under tests/ and is never registered at
import, so it is not one of the core's checks and changes no run. A test puts it in the registry
for its own duration (see test_example_drop.py)."""

from __future__ import annotations

from decimal import Decimal

import numpy as np
from scipy import stats

from othor.engine.detectors import common
from othor.engine.detectors.base import Context, Coverage, Result, Spec, dec, finite, pval

NAME = "weekly_drop"
VERSION = "1"
STRONG_DROP = 0.20  # the latest week is at least a fifth below the usual level


def run(ctx: Context) -> tuple[list[Result], Coverage]:
    cfg = ctx.config(NAME)
    weeks = int(cfg.get("weeks", 12))  # how many weeks before the latest make the usual level
    results: list[Result] = []
    for metric in ctx.active_metrics():  # the spec's order: the same on every run
        series = ctx.series.get(metric, "week")
        if series is None or common.unit(ctx, metric) != "inr":
            continue
        results.append(_test(ctx, metric, series.periods, series.values, weeks))
    eligible = sum(1 for r in results if r.eligible)
    if not results:
        return [], Coverage(NAME, "could_not_run", 0, 0, "metrics", needs="a weekly rupee number")
    return results, Coverage(
        NAME, "ran" if eligible else "could_not_run", eligible, len(results), "metrics"
    )


def _test(ctx: Context, metric: str, periods: tuple, values: np.ndarray, weeks: int) -> Result:
    start = periods[-weeks - 1] if len(periods) > weeks else periods[0]
    r = Result(
        detector=NAME,
        version=ctx.version(NAME, VERSION),
        series=[f"{metric}|week||"],
        metric=metric,
        breakdown="",
        breakdown_value=None,
        window=(start, periods[-1]),
        statistic=None,
        p_value=None,
        effect=None,
        strong=False,
        direction="down",
        money=None,
        money_basis="",
        family=common.family(ctx, metric),
    )
    latest = float(values[-1])
    usual = finite(values[-weeks - 1 : -1])  # the latest week is never part of its own baseline
    if len(usual) < weeks or not np.isfinite(latest):
        r.eligible, r.reason = False, "insufficient history"
        return r
    mean, sd = float(np.mean(usual)), float(np.std(usual, ddof=1))
    if sd == 0 or mean <= 0:
        r.eligible, r.reason = False, "no spread to compare with"
        return r
    # a prediction test: how surprising is one new week, given the weeks before it?
    t = (mean - latest) / (sd * np.sqrt(1 + 1 / len(usual)))
    drop = (mean - latest) / mean
    r.statistic = dec(float(t))
    r.p_value = pval(float(stats.t.sf(t, len(usual) - 1)))
    r.effect = dec(drop)
    r.strong = drop >= STRONG_DROP
    r.state_hint = "assessed"
    if latest < mean:  # money is the shortfall this week, in rupees; a rise has none
        r.money = dec(mean - latest, places=Decimal("0.01"))
        r.money_basis = f"the gap between {metric} this week and its usual level"
    r.slots = {"usual": dec(mean, Decimal("0.01")), "latest": dec(latest, Decimal("0.01"))}
    r.params = {"weeks": weeks}
    return r


SPEC = Spec(NAME, VERSION, "Weekly drop", run)
```

What to notice:

- **`SPEC` is defined but never registered at import.** A core check would end its module with
  `register(SPEC)`. Here, registering at import would add the check to every test in the same
  process, so the test registers it for its own duration.
- **Settings have defaults.** `cfg.get("weeks", 12)` (part 2).
- **The latest week is not part of its own baseline.** `values[-weeks - 1 : -1]` leaves it out;
  including it would make every drop look smaller.
- **Ineligible results say why.** "insufficient history" and "no spread to compare with" are
  reasons a person can read (gate 1).
- **A prediction test.** `t = (mean - latest) / (sd * sqrt(1 + 1/n))` compared with a t
  distribution with `n - 1` degrees of freedom, because one new week is more variable than the
  mean of the old ones.
- **Every number goes through `dec()` or `pval()`** (part 5), and `money` has two decimal places.
- **Money and its basis** are set together, and only for a fall (a rise has no shortfall), so
  gate 3 can judge the result (part 4).
- **There is no randomness here.** If there were, it would use `ctx.rng("...")`.

## 7. The golden test

A check is tested with a **planted pattern** and its **clean twin**: seeded synthetic series where
you know the answer. `tests/detectors/synth.py` has what you need: `weeks()` and `days()` for
dates, `points()` to build series, `noise()` for seeded noise, `spec()` for a spec, and
`context()` for a `Context` with a fixed run date (2 Nov 2026).

The tests for the example are in `tests/detectors/test_example_drop.py`:

```python
# SPDX-License-Identifier: Apache-2.0
"""The worked example of docs/adding-a-check.md, tested the way every check is: a planted drop
fires, its clean twin does not, each gate stops what it should, and the answer is the same
bytes however the input arrives."""

from __future__ import annotations

import random

import numpy as np
import pytest

from othor.engine import detect
from othor.ontology.compiler.api import canonical
from tests.detectors import example_drop
from tests.detectors.synth import context, noise, points, spec, weeks

W = weeks(26)
BOOK = {"kind": "snapshot", "unit": "inr", "agg": "sum"}


@pytest.fixture(autouse=True)
def only_the_example(monkeypatch):
    """Sweep with this one check, for this test only: the core's checks stay as they are."""
    monkeypatch.setattr(detect, "REGISTRY", {example_drop.NAME: example_drop.SPEC})


def _world(last=None, seed=1, sd=50_000, n=26):
    """A weekly rupee number near 2 million. With `last`, the final week is planted at that
    value; without it, the final week is as noisy as every other (the clean twin)."""
    values = 2_000_000 + noise(seed, n, sd)
    if last is not None:
        values[-1] = last
    return context(spec(book=BOOK), points("book", "week", weeks(n), values))


def _only(detection):
    (r,) = detection.results
    return r


def test_a_planted_drop_becomes_a_finding():
    r = _only(detect.run(_world(last=1_300_000)))
    assert r.passed and r.reason is None and r.direction == "down"
    assert float(r.p_value) < 1e-6 and r.strong
    assert abs(float(r.money) - 700_000) < 100_000  # the shortfall against the usual level
    assert detect.state(r) == ("assessed", "high")  # strong, and q is under 0.001


def test_the_clean_twin_does_not_fire():
    for seed in range(10):
        r = _only(detect.run(_world(seed=seed)))  # the same noise, no plant
        assert float(r.p_value) > 0.001 and not r.passed, seed


def test_a_short_history_is_not_tested():
    detection = detect.run(_world(last=1_300_000, n=8))
    r = _only(detection)
    assert not r.eligible and r.reason == "insufficient history"
    assert detection.coverage[0].status == "could_not_run"


def test_a_real_but_small_drop_is_below_materiality():
    # a tiny spread makes a 50 000 drop statistically clear, but it is under the 500 000 floor
    r = _only(detect.run(_world(last=1_950_000, sd=5_000)))
    assert float(r.p_value) < 0.01 and not r.passed and r.reason == "below materiality"


def test_a_flat_series_has_no_spread_to_compare_with():
    ctx = context(spec(book=BOOK), points("book", "week", W, np.full(26, 2_000_000.0)))
    r = _only(detect.run(ctx))
    assert not r.eligible and r.reason == "no spread to compare with"


def test_the_answer_does_not_depend_on_the_order_of_the_input():
    values = 2_000_000 + noise(1, 26, 50_000)
    values[-1] = 1_300_000
    pts = points("book", "week", W, values)
    first = detect.run(context(spec(book=BOOK), list(pts)))
    random.Random(7).shuffle(pts)
    second = detect.run(context(spec(book=BOOK), pts))
    as_json = [r.as_json() for r in first.results]
    assert canonical(as_json) == canonical([r.as_json() for r in second.results])
```

What each test proves:

| Test | What it proves |
|---|---|
| planted drop | the check fires with the right direction, money and confidence, through the real `detect.run` gates |
| clean twin | the same noise without the plant gives no signal (p above 0.001), over ten seeds |
| short history | the check says it could not test, and `Coverage` agrees |
| below materiality | a real but small drop is stopped by gate 3, not reported |
| flat series | a series with no spread (every week the same) is handled instead of dividing by zero |
| order of input | the canonical JSON is the same when the input points arrive shuffled |

A separate test, `tests/detectors/test_adding_a_check_guide.py`, fails when `example_drop.py` or
its test is edited without updating this guide, so the code quoted here stays true. You do not
need it for your own check.

Run the tests (no containers needed):

```sh
OTHOR_TEST_SKIP_DB=1 uv run pytest tests/detectors/test_example_drop.py
```

To prove the tests can fail, break something on purpose: swap `mean - latest` for
`latest - mean` in `t`, or raise `STRONG_DROP` to 0.5, and watch the planted test turn red. Then
put it back.

## 8. From the example to a core check

Only do this once the maintainers have agreed to the check in an issue. The example is one file
and its tests; a core check also needs these, found by searching for an existing check's name
(for example `grep -rn rising_variance othor`):

1. **Register it.** End the module with `register(SPEC)` and add it to the import list in
   `othor/engine/detectors/__init__.py`. The order of that list is the order of Sweep's lists.
2. **Default settings.** Add an entry to `DETECTOR_DEFAULTS` in
   `othor/ontology/compiler/build.py`.
3. **Replay.** Add the name to `VERSIONED` in `othor/engine/sweep.py` (not to `FIRST_KEPT`, which
   is for checks that already existed), and guard the check as shown in part 5 so older runs
   replay as made.
4. **Words.** A finding's wording is built in `othor/engine/sweep_text.py` from the result's
   computed fields (its label, short name, the line, the consequence, the question and the
   quiet-night word). Other places that name each check include `othor/engine/finding_charts.py`
   (the chart), `othor/web/sweep_view.py`, `othor/briefs/actions.py` and
   `othor/engine/proposals.py`. Search for a sibling check's name to find them all.
5. **De-duplication.** Decide where the check sits in the `SPECIFIC` list in
   `othor/engine/detect.py`, which ranks how specific each explanation is.
6. **Tests that count checks.** `tests/web/test_sweep_web.py` asserts that Sweep lists 11 checks,
   and the sample company's golden files in `tests/fixtures/` record every result of a night.
   Both change when a check is added, and tests such as
   `tests/unit/engine/test_plain_check_names.py` may need the new name too.

Code outside the core can add a check without touching these: a plug-in registers its own pool
with `detect.register_pool` (its own FDR threshold, and optionally no money gate), its words with
`sweep_text.register_words`, and its chart with `sweep_charts.register_drawn`. See the
docstring of `othor/core/plugins.py`.

## 9. Before you send it

From CONTRIBUTING.md: keep the pull request small, with tests, give every new source file its
SPDX line, and sign the CLA the first time.

```sh
make lint type spdx
OTHOR_TEST_SKIP_DB=1 uv run pytest tests/detectors tests/unit/engine
```

`make test-fast` runs everything that needs no containers; it takes a while.

Some code comments point to internal design notes such as `docs/04`. Those are not in this
repository, and the code and its tests are the reference here.
