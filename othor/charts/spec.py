# SPDX-License-Identifier: Apache-2.0
"""ChartSpec v1 (docs/12): a library-neutral, JSON-serialisable description of one chart.

Values are copied from computed results with their provenance; the renderers never compute.
`role` decides colour; sizes and styling belong to the renderer.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

SPEC_VERSION = 1
KINDS = (
    "sparkline",
    "line",
    "step",
    "bars_contribution",
    "waterfall",  # a total, each part's move, the next total (the Test tab, M15.3)
    "bars_share",
    "gap_block",
    "scatter",
    "dumbbell",
    "range_bar",  # a forecast's likely range on a track, its expected value, a goal (M19.5)
    "stacked_share",  # 0.29: each period's shares stacked to 100% (receivables by age)
    "heatmap",  # 0.29: rows (weekdays) by columns (weeks), darker is more
    "bullet",  # 0.29: a goal's track, its bad side tinted, the likely range and the heading
    "small_multiples",  # 0.29: one small line per series on the same scale
    "columns",  # Sweep charts (preview, 26 Nov 2026): upright bars by category or period
    "funnel",  # the Detailed Sweep report (0.61.0): steps that only narrow, widths on a log scale
)
# good (Sweep charts preview): a move the number's good direction reads as good news (0.40)
ROLES = ("positive", "negative", "neutral", "muted", "edge", "good")
Kind = Literal[
    "sparkline",
    "line",
    "step",
    "bars_contribution",
    "waterfall",
    "bars_share",
    "gap_block",
    "scatter",
    "dumbbell",  # two series over the same categories: each row joins its two values
    "range_bar",  # categories low, high, expected (labels: their text); a threshold: the goal
    "stacked_share",  # one series per part (bottom first), points: (period, share 0–1)
    "heatmap",  # one series per row (its name the row label), points: (column date, value)
    "bullet",  # categories low, high, expected, bad_above (1 or 0); a threshold: the goal
    "small_multiples",  # one series per panel; emphasis: the one to look at
    "columns",  # categories: one upright bar each (label above it); series[0]: a muted bar
    # behind each key; vline/point/region annotations name category keys
    "funnel",  # categories: one step each, top first (value: its count, label: its name)
]
# edge: just outside its band, dark with a ring (M15.3)
Role = Literal["positive", "negative", "neutral", "muted", "edge", "good"]
Point = tuple[str, float]


class SpecError(ValueError):
    pass


def _points(xs: tuple[Point, ...] | list[Point]) -> tuple[Point, ...]:
    """Canonical points: (ISO date, float), so JSON and SVG bytes don't depend on int/float."""
    return tuple((str(a), float(b)) for a, b in xs)


@dataclass(frozen=True)
class Unit:
    type: Literal[
        "currency", "percent", "days", "hours", "count", "ratio", "times", "metres", "ms", "seconds"
    ] = "count"
    code: str | None = None
    scale: Literal["cr", "l", "b", "m", "k", "none"] = (
        "none"  # crore, lakh; $ billions, millions, thousands
    )
    decimals: int = 0


# the company's time zone for the charts a run or a request makes (#394): set around a night and
# its replay from the run's spec (`orchestrator.execute`, `replay.replay`); a web request's comes
# from the display zone (`fmt`)
_TZ: ContextVar[str | None] = ContextVar("othor_chart_tz", default=None)
INDIA = "Asia/Kolkata"


@contextmanager
def chart_tz(tz: str | None) -> Iterator[None]:
    token = _TZ.set(tz or None)
    try:
        yield
    finally:
        _TZ.reset(token)


def default_tz() -> str:
    """A new chart's zone: the company's from brief rules 17 (#394: a US company's charts said
    Asia/Kolkata); before, always India's, so a run made then replays as made."""
    from othor.briefs import rules
    from othor.core import fmt

    if not rules.at_least(17):
        return INDIA
    return _TZ.get() or fmt.display_zone()


@dataclass(frozen=True)
class Period:
    grain: Literal["day", "week", "month", "quarter", "year"] = "month"
    from_: str | None = None
    to: str | None = None
    tz: str = field(default_factory=default_tz)


@dataclass(frozen=True)
class Axis:
    type: Literal["time", "category"] = "time"
    label: str | None = None


@dataclass(frozen=True)
class YAxis:
    label: str | None = None
    zero_based: bool = False
    # a faint line at 0 and signed ticks: a chart of changes (Summary's % and ABS, #65)
    zero_line: bool = False
    # Sweep charts (preview): the axis names its unit once ("₹ L", "₹ Cr") on either side, at any
    # money scale; written only when set
    caption: bool = False


@dataclass(frozen=True)
class Series:
    id: str
    name: str
    role: Role
    points: tuple[Point, ...]
    style: Literal["line", "bar", "area", "dots", "smooth", "dotted"] = (
        "line"  # smooth, dotted: Summary (M16.3)
    )
    emphasis: bool = False
    # Sweep charts (preview, 26 Nov 2026); each written only when set, so stored specs keep
    # their bytes. scale "own": the line on its own range (two numbers with no shared unit), no
    # value ticks when every line has its own; unit: that line's unit for its labels and hover;
    # shift: drawn this many periods (of `period.grain`) later than its dates (an outside
    # number moved on by its lead); the points and the hover keep the real dates
    scale: Literal["shared", "own"] = "shared"
    unit: Unit | None = None
    shift: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "points", _points(self.points))


@dataclass(frozen=True)
class Band:
    series_id: str
    level: float
    lower: tuple[Point, ...]
    upper: tuple[Point, ...]
    source: str = "forecast"
    forecast_run_id: str | None = None
    role: Role = "muted"  # forecast band: muted grey; a spread band (p10–p90): negative;
    # What's ahead's likely range: positive (cyan, as the range bar)
    label: str | None = None
    # Sweep charts (preview): a stronger fill with its two edges drawn (a spread that is the
    # finding); written only when set
    emphasis: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "lower", _points(self.lower))
        object.__setattr__(self, "upper", _points(self.upper))


@dataclass(frozen=True)
class Annotation:
    # horizon (Forecasts 1.0, F3; `line` only): `at` the last period the forecast can see to (a
    # dashed marker, `label`); its range past `at` is drawn lighter; `to` runs the x axis on to
    # that date (the assumption zone past the stored periods, shaded by a `region`)
    # mark (Summary 1.1; `line` and `sparkline`): a dot on the line at `at`/`value` with its
    # `label` beside it ("High ₹70.2 L"), above it in the upper half of the chart, else below;
    # a `vline` on a sparkline is drawn thin with its label at the top (a line's turning point)
    # level (Sweep charts preview; `line` and `step`): a flat segment at `value` from `from_` to
    # `to` with its `label` ("₹63.6 L before"), the level a step left or reached
    # on `columns`: `at`, `from_` and `to` name category keys; a vline's `value` (0–1) is where
    # across its column it stands (0: the left edge), a point is a ring above the bar
    type: Literal["vline", "region", "threshold", "point", "horizon", "mark", "level"]
    at: str | None = None
    from_: str | None = None
    to: str | None = None
    label: str | None = None
    role: Role | None = None
    style: Literal["solid", "dashed"] | None = None
    value: float | None = None


@dataclass(frozen=True)
class Category:
    key: str
    value: float
    role: Role
    total: bool = False
    label: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", float(self.value))


@dataclass(frozen=True)
class ChartSpec:
    id: str
    kind: Kind
    title: str
    alt_text: str
    unit: Unit = field(default_factory=Unit)
    period: Period = field(default_factory=Period)
    x: Axis = field(default_factory=Axis)
    y: YAxis = field(default_factory=YAxis)
    series: tuple[Series, ...] = ()
    band: Band | None = None
    annotations: tuple[Annotation, ...] = ()
    categories: tuple[Category, ...] = ()
    provenance: dict[str, str] = field(default_factory=dict)
    explore: dict[str, Any] = field(default_factory=dict)
    spec_version: int = SPEC_VERSION

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise SpecError(f"unknown chart kind: {self.kind}")
        if not self.alt_text:
            raise SpecError("alt_text is required (email alt text, screen readers)")
        roles = [s.role for s in self.series] + [c.role for c in self.categories]
        roles += [a.role for a in self.annotations if a.role]
        roles += [self.band.role] if self.band else []
        bad = [r for r in roles if r not in ROLES]
        if bad:
            raise SpecError(f"unknown role(s): {bad}")
        if self.band and self.band.series_id not in {s.id for s in self.series}:
            raise SpecError("band refers to a series that isn't in the spec")
        for a in self.annotations:
            if a.type == "horizon" and (not a.at or self.kind != "line"):
                raise SpecError("a horizon needs its date (`at`) and a line chart")
            if a.type == "mark" and (
                not a.at or a.value is None or self.kind not in ("line", "sparkline")
            ):
                raise SpecError("a mark needs its date, its value and a line or sparkline")
            if a.type == "level" and (
                not a.from_ or not a.to or a.value is None or self.kind not in ("line", "step")
            ):
                raise SpecError("a level needs its dates, its value and a line or step chart")
        if self.kind == "columns":
            keys = {c.key for c in self.categories}
            if not keys:
                raise SpecError("columns need categories")
            if any(k not in keys for s in self.series for k, _ in s.points):
                raise SpecError("a columns series names a key that isn't a category")
        if self.kind == "dumbbell":
            keys = [[k for k, _ in s.points] for s in self.series]
            if len(keys) != 2 or keys[0] != keys[1] or not keys[0]:
                raise SpecError("a dumbbell needs two series over the same categories")

    # JSON ------------------------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        d = _rename(asdict(self), out=True)
        # a field added after v1 is written only when set, so every chart stored before it keeps
        # its exact bytes (stored issues, goldens, replay); `zero_line` (#65, 15 Nov 2026)
        if not d["y"].get("zero_line"):
            d["y"].pop("zero_line", None)
        # Sweep charts (preview): the same for the fields added then
        if not d["y"].get("caption"):
            d["y"].pop("caption", None)
        if d.get("band") and not d["band"].get("emphasis"):
            d["band"].pop("emphasis", None)
        for sd in d["series"]:
            for k, default in (("scale", "shared"), ("unit", None), ("shift", 0)):
                if sd.get(k) == default:
                    sd.pop(k, None)
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ChartSpec:
        d = _rename(d, out=False)
        if d.get("spec_version", SPEC_VERSION) != SPEC_VERSION:
            raise SpecError(f"unsupported spec_version {d.get('spec_version')}")
        pts = lambda xs: tuple((str(a), float(b)) for a, b in xs)  # noqa: E731
        return cls(
            id=d["id"],
            kind=d["kind"],
            title=d["title"],
            alt_text=d["alt_text"],
            unit=Unit(**d.get("unit", {})),
            period=Period(**d.get("period", {})),
            x=Axis(**d.get("x", {})),
            y=YAxis(**d.get("y", {})),
            series=tuple(
                Series(
                    **{
                        **sd,
                        "points": pts(sd["points"]),
                        **({"unit": Unit(**sd["unit"])} if sd.get("unit") else {}),
                    }
                )
                for sd in d.get("series", [])
            ),
            band=Band(
                **{**d["band"], "lower": pts(d["band"]["lower"]), "upper": pts(d["band"]["upper"])}
            )
            if d.get("band")
            else None,
            annotations=tuple(Annotation(**a) for a in d.get("annotations", [])),
            categories=tuple(Category(**c) for c in d.get("categories", [])),
            provenance=dict(d.get("provenance", {})),
            explore=dict(d.get("explore", {})),
        )

    @classmethod
    def from_json(cls, text: str) -> ChartSpec:
        return cls.from_dict(json.loads(text))


def _rename(obj: Any, *, out: bool) -> Any:
    """Python can't name a field `from`; the JSON form uses `from` (docs/12)."""
    a, b = ("from_", "from") if out else ("from", "from_")
    if isinstance(obj, dict):
        return {(b if k == a else k): _rename(v, out=out) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_rename(v, out=out) for v in obj]
    return obj


__all__ = [
    "Annotation",
    "Axis",
    "Band",
    "Category",
    "ChartSpec",
    "Period",
    "Series",
    "SpecError",
    "Unit",
    "YAxis",
    "fields",
]
