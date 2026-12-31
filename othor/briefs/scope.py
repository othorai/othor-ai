# SPDX-License-Identifier: Apache-2.0
"""A brief's scope (docs/04 §8): which findings, tiles and watches it covers, applied before
ranking. Scope = the metrics it covers (None: every metric), the areas it covers (`areas`,
Advanced Intelligence Phase 0 §8: a metric's area or a Discover group's key; absent or None:
every area; "Other numbers" takes the metrics without an area) and breakdown values left out
("Export left out · it has its own brief", 4d3). Metrics and areas both apply.

Members 2.0 (0.49): a person's scope has the same shape, plus `only` (only these values of a
breakdown: {"region": ["North"]}) and three switches: `company_totals` (whole-company figures of a
number that splits by an `only` breakdown; default off), `shared_numbers` (a number computed from
one of theirs, or one theirs is computed from; default on) and `can_suggest` (Business Model
changes sent to the admins' To review; default on). Members 3.0 (0.50): `adds`, single numbers
outside the person's areas, each whole or at its own places ([{"metric", "only", "label"}]:
"Dispatch time at Coimbatore only"), with nothing else of that area; a malformed one shows nothing.
A number with none of the `only` breakdowns
(cash, say) is whole-company for whoever covers its area. A finding on a breakdown `only` can't
place (a customer, for a zone) is left out: never shown when it can't be told to be in. `in_view`
is the one check a page, partial, tool or link asks for a viewer; a scope with no `only` and no
switches (and no `adds`) keeps the briefs' old behaviour byte for byte."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from othor.briefs import rules
from othor.ontology.areas import OTHER

# a person's switches (Members 2.0): only a person's part has them, a brief's scope never does
SWITCHES = ("company_totals", "shared_numbers", "can_suggest")


def areas_of(scope: dict[str, Any]) -> list[str] | None:
    """The areas a brief covers; None: every area. From rules 8 an empty list is every area too
    (#207: the brief editor saved [] for a company with no areas, and its brief then left out every
    watch, goal and item). A person's part (it has the switches) with no area ticked is no area:
    someone given single numbers only (`adds`) sees those, never the whole company."""
    a = scope.get("areas")
    if a == [] and any(k in scope for k in SWITCHES):
        return []
    return None if a == [] and rules.at_least(8) else a


def _area_ok(spec: dict[str, Any], metric: str | None, areas: list[str] | None) -> bool:
    if areas is None or metric is None:
        return True
    area = (spec.get("metrics", {}).get(metric) or {}).get("area")
    return (area or OTHER) in areas


def _ok(spec: dict[str, Any], metric: str | None, scope: dict[str, Any]) -> bool:
    return _metric_ok(spec, metric, scope.get("metrics")) and _area_ok(
        spec, metric, areas_of(scope)
    )


def _metric_ok(spec: dict[str, Any], metric: str | None, metrics: list[str] | None) -> bool:
    if metrics is None or metric is None:
        return True
    fam = (spec.get("metrics", {}).get(metric) or {}).get("family")
    return metric in metrics or (fam is not None and fam in metrics)


def only_of(scope: dict[str, Any] | None) -> dict[str, list[str]]:
    """The scope's `only` ({breakdown: [values]}); {} for none."""
    raw = (scope or {}).get("only") or {}
    return {str(k): [str(x) for x in v] for k, v in raw.items() if v}


def _splits(spec: dict[str, Any], metric: str | None, only: dict[str, list[str]]) -> bool:
    """Whether a number splits by one of `only`'s breakdowns (else it's whole-company)."""
    if metric is None:
        return True
    bds = (spec.get("metrics", {}).get(metric) or {}).get("breakdowns")
    return bds is None or any(b in only for b in bds)


def value_in(scope: dict[str, Any] | None, breakdown: str | None, value: Any) -> bool:
    """Whether one breakdown value is in the scope's `only`: a value of an `only` breakdown must be
    listed; a value of another breakdown can't be placed, so it is out while `only` is set."""
    only = only_of(scope)
    if not only:
        return True
    if breakdown in only:
        return str(value) in only[str(breakdown)]
    return False


def _add(scope: dict[str, Any] | None, metric: str | None) -> dict[str, Any] | None:
    """The scope's single number for `metric` (Members 3.0, `adds`), or None."""
    if metric is None:
        return None
    for a in (scope or {}).get("adds") or []:
        if isinstance(a, dict) and a.get("metric") == metric:
            return a
    return None


def _add_place(spec: dict[str, Any], add: dict[str, Any], metric: str, b: Any, v: Any) -> bool:
    """Whether one point of an added number is the person's: any point when it was added whole,
    else a value of its own places; its total only when it doesn't split by them. A malformed
    `only` shows nothing (fail closed)."""
    raw = add.get("only") or {}
    if not isinstance(raw, dict) or not all(isinstance(x, list) for x in raw.values()):
        return False
    only = {str(k): [str(x) for x in vs] for k, vs in raw.items() if vs}
    if not only:
        return True
    if v is not None and b:
        return str(b) in only and str(v) in only[str(b)]
    bds = (spec.get("metrics", {}).get(metric) or {}).get("breakdowns") or []
    return not any(x in only for x in bds)


def added_ok(
    spec: dict[str, Any], scope: dict[str, Any] | None, metric: Any, b: Any, v: Any
) -> bool:
    """One point of a number the person was given on its own (`adds`): theirs or not."""
    a = _add(scope, metric)
    return a is not None and _add_place(spec, a, str(metric), b or None, v if b else None)


def _pinned_elsewhere(spec: dict[str, Any], metric: str | None, scope: dict[str, Any]) -> bool:
    """A number fixed to a value outside the scope's `only` ("Export share" reads Export's rows
    only): its own or a component's definition names one of `others`, the values the scope was
    chosen against (stored with it at invite time), as a quoted value or in its name."""
    others = [str(v) for vals in ((scope.get("others") or {}).values()) for v in vals or []]
    if not others or metric is None:
        return False
    metrics = spec.get("metrics") or {}
    seen: set[str] = set()
    todo = [metric]
    while todo:
        k = todo.pop()
        if k in seen:
            continue
        seen.add(k)
        m = metrics.get(k) or {}
        # the total's queries only: a breakdown's own query may map every value by name
        text = " ".join(str(q) for g, q in (m.get("queries") or {}).items() if g.endswith(":"))
        words = f"{m.get('name') or ''} {m.get('description') or ''}"
        for v in others:
            if f"'{v}'" in text or re.search(rf"(?<![\w-]){re.escape(v)}(?![\w-])", words):
                return True
        todo += list(m.get("components") or [])
    return False


def _place_ok(
    spec: dict[str, Any], scope: dict[str, Any], metric: str | None, b: str | None, v: Any
) -> bool:
    """`only` on one item: a value of a breakdown must be in it; a company total (no value) only
    with `company_totals`, unless its number doesn't split by `only`'s breakdowns at all."""
    only = only_of(scope)
    if not only:
        return True
    if v is not None and b:
        return value_in(scope, b, v)
    if _pinned_elsewhere(spec, metric, scope):
        return False
    return bool(scope.get("company_totals")) or not _splits(spec, metric, only)


def place_in(
    spec: dict[str, Any], scope: dict[str, Any], metric: str | None, b: Any, v: Any
) -> bool:
    """`only` on one stored point of a number, whichever area the number is in (a part of a
    number the person may see, read to work it out): a value they cover, or a total they may
    see."""
    if scope.get("nothing"):
        return False
    if added_ok(spec, scope, metric, b, v):
        return True
    if _only_added(spec, scope, metric):
        return False
    return _place_ok(spec, scope, metric, b or None, v if b else None)


def numbers_of(spec: dict[str, Any], f: dict[str, Any]) -> list[str]:
    """Every Business Model number a finding is about: its own, and any other its tested series or
    its entities name (a pair that stopped moving together is about both)."""
    known = spec.get("metrics") or {}
    more = [str(x).split("|", 1)[0] for x in f.get("series") or []]
    more += [str(x) for x in f.get("entities") or []]
    own = [str(f["metric"])] if f.get("metric") else []
    return list(dict.fromkeys(own + [k for k in more if k in known]))


def _names_other_parts(scope: dict[str, Any], f: dict[str, Any]) -> bool:
    """A finding across the values of a breakdown (which customers hold most of a number, a fall
    one region hides behind another's rise): it has no one value, names several, and is not a
    company total. A missing record is about the entities it names, so it is placed by them."""
    b, v = f.get("breakdown") or None, f.get("breakdown_value")
    if b is None or v is not None:
        return False
    a = _add(scope, f.get("metric"))
    only = only_of(a) if a is not None else only_of(scope)
    if not only:
        return False
    ents = {str(x) for x in f.get("entities") or []}
    one = f.get("detector") == "missing_records"
    return not (one and ents and ents <= set(only.get(str(b)) or []))


def finding_in(spec: dict[str, Any], scope: dict[str, Any], f: dict[str, Any]) -> bool:
    """Whether a finding is in a scope. 0.61.19 (a private report, 28 Dec 2026): every number it
    names must be, not its first alone, and one that names several values of a breakdown is never
    read as a company total. A brief made by rules 1–19 keeps its own reading (replay); a person's
    part (it has the switches) is always read the strict way."""
    if any(k in scope for k in SWITCHES) or rules.at_least(20):
        if _names_other_parts(scope, f):
            return False
        for k in numbers_of(spec, f)[1:]:
            other = {"metric": k, "breakdown": f.get("breakdown")}
            if not _finding_in(spec, scope, {**other, "breakdown_value": f.get("breakdown_value")}):
                return False
    return _finding_in(spec, scope, f)


def _finding_in(spec: dict[str, Any], scope: dict[str, Any], f: dict[str, Any]) -> bool:
    if scope.get("nothing"):
        return False
    if added_ok(spec, scope, f.get("metric"), f.get("breakdown"), f.get("breakdown_value")):
        return True
    if not _ok(spec, f.get("metric"), scope):
        return False
    if only_of(scope) and not _place_ok(
        spec, scope, f.get("metric"), f.get("breakdown"), f.get("breakdown_value")
    ):
        return False
    out = scope.get("exclude") or {}
    b, v = f.get("breakdown") or "", f.get("breakdown_value")
    if v is not None and v in (out.get(b) or []):
        return False
    left = {x for vals in out.values() for x in vals}
    # a finding about excluded values only (every entity it names is left out)
    ents = set(f.get("entities") or [])
    return not (ents and ents <= left)


def metric_in(spec: dict[str, Any], scope: dict[str, Any], metric: str | None) -> bool:
    """A watch or goal belongs to a brief (decided 7 Nov 2026): an unscoped brief keeps
    everything; a scoped one only what is about its metrics: the item's metric, or a metric it's
    computed from, is in scope. An item with no metric (a count from a finding) is company-wide,
    so only unscoped briefs show it. Nothing is deleted: it stays in Sweep and the Ontology."""
    if scope.get("nothing"):
        return False
    if _add(scope, metric) is not None:  # a number given on its own (Members 3.0)
        return True
    if scope.get("metrics") is None and areas_of(scope) is None:
        return True
    if metric is None:
        return False
    if _pinned_elsewhere(spec, metric, scope):  # a number about another region (0.49)
        return False
    if scope.get("shared_numbers") is False:  # a member's switch: their areas' own numbers only
        return _ok(spec, metric, scope)
    seen: set[str] = set()
    todo = [metric]
    while todo:
        k = todo.pop()
        if k in seen:
            continue
        seen.add(k)
        if _ok(spec, k, scope):
            return True
        todo += list((spec.get("metrics", {}).get(k) or {}).get("components") or [])
    return False


def focus(spec: dict[str, Any], version: dict[str, Any]) -> list[str] | None:
    """A focused brief's numbers (Option A, owner 20 Nov 2026): a brief with picked numbers
    (`headline`) and no other scope shows items on its own numbers first. The picked numbers and
    the numbers each is directly computed from (one level), sorted; None when the brief isn't
    focused: the default brief (it keeps the whole company), a brief with no picked numbers, or
    one scoped by its metrics or areas (that scope applies as it always has)."""
    if version.get("default"):
        return None
    sc = version.get("scope") or {}
    if sc.get("metrics") is not None or areas_of(sc) is not None:
        return None
    head = [str(m) for m in version.get("headline") or []]
    if not head:
        return None
    # one level (owner, 20 Nov 2026): a picked number and its direct parts, never their parts in
    # turn, so a Receivables brief (DSO is computed from net revenue) doesn't lead with revenue
    metrics = spec.get("metrics", {})
    seen = set(head)
    for k in head:
        seen.update(str(c) for c in (metrics.get(k) or {}).get("components") or [])
    return sorted(seen)


def in_brief(spec: dict[str, Any], version: dict[str, Any]) -> Callable[[dict[str, Any]], bool]:
    """Whether a finding is one of this brief's: in its scope, and, for a focused brief, about
    one of its numbers, a number they're computed from, or a number computed from them
    (`metric_in`'s walk). A finding with no metric is company-wide: not in a focused brief."""
    sc = version.get("scope") or {}
    nums = focus(spec, version)
    on: dict[str, Any] = {"metrics": nums, "exclude": {}}

    def check(f: dict[str, Any]) -> bool:
        if not finding_in(spec, sc, f):
            return False
        return nums is None or (f.get("metric") is not None and metric_in(spec, on, f["metric"]))

    return check


def watch_in(spec: dict[str, Any], scope: dict[str, Any], w: dict[str, Any]) -> bool:
    ind = w.get("indicator") or {}
    if _add(scope, ind.get("metric")) is not None and not scope.get("nothing"):
        return added_ok(
            spec, scope, ind.get("metric"), ind.get("breakdown"), ind.get("breakdown_value")
        ) or _own_watch(spec, scope, ind)
    return _own_watch(spec, scope, ind)


def _own_watch(spec: dict[str, Any], scope: dict[str, Any], ind: dict[str, Any]) -> bool:
    if _only_added(spec, scope, ind.get("metric")):
        return False
    if not metric_in(spec, scope, ind.get("metric")):
        return False
    return _place_ok(
        spec, scope, ind.get("metric"), ind.get("breakdown"), ind.get("breakdown_value")
    )


def _own_metric(spec: dict[str, Any], scope: dict[str, Any], metric: Any) -> bool:
    """`metric_in` by the person's areas and numbers alone, their single numbers set aside."""
    rest = {k: v for k, v in scope.items() if k != "adds"}
    return metric_in(spec, rest, metric)


def _only_added(spec: dict[str, Any], scope: dict[str, Any], metric: Any) -> bool:
    """A number the person has only as a single number (`adds`): its own places decide, never
    their areas' rules (a total of a number that doesn't split by their region)."""
    return _add(scope, metric) is not None and not _own_metric(spec, scope, metric)


def watch_in_brief(spec: dict[str, Any], version: dict[str, Any], w: dict[str, Any]) -> bool:
    """A watch for this brief's What to do (0.33.1): in its scope, and, for a focused brief,
    on one of its numbers, the same rule as its items (`in_brief`). The live Dispatch brief
    offered the receivables and customer watches before; the Watching line keeps `watch_in`."""
    ind = w.get("indicator") or {}
    f = {
        "metric": ind.get("metric"),
        "breakdown": ind.get("breakdown"),
        "breakdown_value": ind.get("breakdown_value"),
        "entities": [ind["breakdown_value"]] if ind.get("breakdown_value") else [],
    }
    return watch_in(spec, version.get("scope") or {}, w) and in_brief(spec, version)(f)


def tile_in(spec: dict[str, Any], scope: dict[str, Any], metric: str) -> bool:
    """A brief's tile is a whole-company figure: in scope, and (for a brief with `only`, Members
    2.0) only when its number doesn't split by `only`'s breakdowns or company totals are on. A
    brief without `only` keeps `metric_in`'s answer, byte for byte."""
    if added_ok(spec, scope, metric, None, None):
        return True
    if _only_added(spec, scope, metric):
        return False
    return metric_in(spec, scope, metric) and _place_ok(spec, scope, metric, None, None)


def goal_in(spec: dict[str, Any], scope: dict[str, Any], g: dict[str, Any]) -> bool:
    if not scope.get("nothing") and added_ok(
        spec, scope, g.get("metric"), g.get("breakdown"), g.get("breakdown_value")
    ):
        return True
    if _only_added(spec, scope, g.get("metric")):
        return False
    if not metric_in(spec, scope, g.get("metric")):
        return False
    return _place_ok(spec, scope, g.get("metric"), g.get("breakdown"), g.get("breakdown_value"))


# --- Members 2.0 (0.49): a person's view -------------------------------------------------------

EVERYTHING = None  # the super admin's and an admin's view: the whole company
# a member with no scope stored: nothing at all (fail closed; survives a copy, unlike identity)
NOTHING: dict[str, Any] = {"nothing": True, "areas": ["_"], "metrics": ["_"], "only": {"_": ["_"]}}


def is_nothing(scope: dict[str, Any] | None) -> bool:
    return bool((scope or {}).get("nothing"))


def _subset(inner: list[str] | None, outer: list[str] | None) -> bool:
    if outer is None:
        return True
    return inner is not None and set(inner) <= set(outer)


def fits_inside(
    inner: dict[str, Any], outer: dict[str, Any], spec: dict[str, Any] | None = None
) -> bool:
    """Whether a brief's scope (`inner`) shows nothing outside a person's (`outer`): its areas and
    numbers within theirs, for each of their `only` breakdowns only values they cover, and, when
    their switch for numbers shared with other areas is off, no such number (told from `spec`;
    without it the brief is left out)."""
    if outer.get("nothing"):
        return False
    if not _subset(areas_of(inner), areas_of(outer)):
        return False
    if not _subset(inner.get("metrics"), outer.get("metrics")):
        return False
    if outer.get("shared_numbers") is False and inner.get("shared_numbers") is not False:
        known = (spec or {}).get("metrics") or {}
        if not known or any(
            metric_in(spec or {}, inner, k)
            and not (_ok(spec or {}, k, outer) or _add(outer, k) is not None)
            for k in known
        ):
            return False
    mine = only_of(inner)
    return all(k in mine and set(mine[k]) <= set(v) for k, v in only_of(outer).items())


def view_of(viewer: Any) -> dict[str, Any] | None:
    """A viewer's scope: None (everything) for the super admin and admins; a member's stored
    scope, or NOTHING when none is stored (never read as everything)."""
    if viewer is None:
        return EVERYTHING
    if isinstance(viewer, dict):
        return viewer
    if getattr(viewer, "role", "owner") in ("owner", "admin"):
        return EVERYTHING
    sc = getattr(viewer, "scope", None)
    return dict(sc) if sc else NOTHING


def in_view(viewer: Any, kind: str, thing: Any, spec: dict[str, Any] | None) -> bool:
    """The one check (Members 2.0): whether `viewer` (a Viewer, a scope dict, or None for the
    whole company) may see `thing`. Kinds: "finding", "watch", "goal" (their dicts), "metric" (a
    key: its name and definition), "total" (a whole-company figure of a number), "value"
    ((breakdown, value)), "brief" (a brief's scope)."""
    sc = view_of(viewer)
    if sc is None:
        return True
    if is_nothing(sc):
        return False
    spec = spec or {}
    if kind == "finding":
        return finding_in(spec, sc, thing)
    if kind == "watch":
        return watch_in(spec, sc, thing)
    if kind == "goal":
        return goal_in(spec, sc, thing)
    if kind == "metric":  # the number itself: its name, definition, a line about it
        return metric_in(spec, sc, thing)
    if kind == "total":  # a whole-company figure of a number
        if added_ok(spec, sc, thing, None, None):
            return True
        if _only_added(spec, sc, thing):
            return False
        return metric_in(spec, sc, thing) and _place_ok(spec, sc, thing, None, None)
    if kind == "value":
        b, v = thing
        return value_in(sc, b, v)
    if kind == "brief":
        return fits_inside(dict(thing or {}), sc, spec)
    return False


def covers_line(scope: dict[str, Any] | None) -> str:
    """A person's part in plain words: "Sales, North"; "Sales and Finance"; "Everything" for no
    scope (admins)."""
    if not scope:
        return "Everything"
    areas = areas_of(scope)
    parts = []
    what = " and ".join(areas) if areas else ("Their numbers" if scope.get("metrics") else "")
    if what:
        parts.append(what)
    where = [v for vals in only_of(scope).values() for v in vals]
    if where or areas != []:
        parts.append(" and ".join(where) if where else "whole company")
    added = [
        str(a.get("label") or a.get("metric"))
        for a in scope.get("adds") or []
        if isinstance(a, dict)
    ]
    line = ", ".join(parts)
    if added and not line:
        return " and ".join(added)
    return f"{line}, and {' and '.join(added)}" if added else line


def viewer_keeps(spec: dict[str, Any] | None, kind: str, thing: Any) -> bool:
    """`in_view` for this request's viewer (`othor.core.viewing`): True outside a member's
    request (the night, an admin), else whether the member may see it."""
    from othor.core import viewing

    view = viewing.scope()
    return view is None or in_view(view, kind, thing, dict(spec or {}))
