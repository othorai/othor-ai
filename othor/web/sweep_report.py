# SPDX-License-Identifier: Apache-2.0
"""Sweep by brief and the Detailed Sweep report (0.61.0, the owner's previews G3h and J1 of 20 Dec
2026).

- **Sweep's findings by brief** (`brief_groups`): the open findings in the groups the night's facts
  record (`night_facts`, `outputs/facts.json`) puts them in, never worked out again: "In the
  Leadership brief" (its items in the brief's order, then the lines still open, then what the
  stored issue lists under "Also worth a look"), each other brief as stored, "Not in a brief",
  and "Also found" last (the no-money list, each tagged with the brief that shows it).
- **The Detectors table** (`detector_groups`): Running (each check's findings today, by the one
  count, `figures.found_by_check`) and Not running (could not run, or not on).
- **The Detailed Sweep report** (`report`): every test of the night by where it stopped
  (`engine.sweep_funnel`, from the gate's stored reasons): the funnel (a `funnel` ChartSpec), and
  one table per stage with each test's p value and q value.

A member's run view holds their part only (`sweep_view.load`), so every count here is over it.
No model, no stored word edited: every figure is the run's, through the one formatter."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor import figures, night_facts
from othor.charts.spec import Category, ChartSpec
from othor.core import fmt
from othor.core.config import Settings
from othor.core.numbers import N
from othor.engine import sweep_funnel, sweep_text
from othor.web import sweep_view as sv

ALSO_WORTH = "Also worth a look"
P_TEXT = "The chance of a move this big from noise alone, looking at this one test by itself."
TINY = Decimal("0.000001")


def brief_name(name: str) -> str:
    """ "Leadership" → "Leadership brief"; a name that already says brief stays as it is."""
    n = str(name or "").strip()
    return n if n.lower().endswith("brief") else f"{n} brief"


def det_icon(key: str) -> str:
    """A check's icon in the sprite (0.61.0): "det-" and its key."""
    return "det-" + str(key).replace("_", "-")


def _issues(s: Session, run: Any) -> dict[str, dict[str, Any]]:
    """Tonight's stored issue of each brief, by brief id (for its "Also worth a look")."""
    from othor.briefs.models import BriefIssue

    out: dict[str, dict[str, Any]] = {}
    for i in s.scalars(
        sa.select(BriefIssue).where(BriefIssue.run_id == run.id).order_by(BriefIssue.created_at)
    ):
        out.setdefault(str(i.brief_id), dict(i.body or {}))
    return out


def _brief_order(rec: dict[str, Any]) -> list[str]:
    briefs = rec.get("briefs") or {}
    lead = (rec.get("night") or {}).get("lead_brief")
    return ([lead] if lead in briefs else []) + [b for b in briefs if b != lead]


def brief_groups(
    rv: sv.RunView,
    s: Session,
    settings: Settings,
    rows: list[dict[str, Any]],
    also: list[dict[str, Any]],
) -> dict[str, Any]:
    """The Findings tab's groups. `rows`: `sweep_view.finding_rows` (the brief ranking's order);
    `also`: `sweep_view.also_found`. Returns {"groups": [...], "also": [...]}: each group
    {"title", "n", "rows", "worth"} ("worth": the brief's "Also worth a look" findings, last)."""
    rec = night_facts.for_run(s, settings, rv.run)
    briefs = rec.get("briefs") or {}
    facts = night_facts.by_fingerprint(rec)
    issues = _issues(s, rv.run) if briefs else {}
    by_fp = {c["fp"]: c for c in rows}
    used: set[str] = set()
    groups: list[dict[str, Any]] = []
    nomoney: dict[str, str] = {}  # an Also found item's key → the brief that shows it
    for bid in _brief_order(rec):
        b = briefs[bid]
        items = [fp for fp in b.get("items") or []]
        # what rides with an item (rules 16) sits after its item
        riding = sorted(
            (
                fp
                for fp, x in facts.items()
                if fp not in items and "item" in ((x.get("briefs") or {}).get(bid) or {})
            ),
            key=lambda fp: (facts[fp]["briefs"][bid]["item"], fp),
        )
        order = items + riding + [fp for fp in b.get("still_open") or []]
        mine = [by_fp[fp] for fp in order if fp in by_fp and fp not in used]
        used.update(c["fp"] for c in mine)
        worth = []
        for i in issues.get(bid, {}).get("also_items") or []:
            fp = str(i.get("fingerprint") or "")
            if i.get("kind") == "nomoney":
                nomoney.setdefault(fp, brief_name(b.get("name") or ""))
            elif fp in by_fp and fp not in used:
                worth.append(by_fp[fp])
                used.add(fp)
        if mine or worth:
            groups.append(
                {
                    "title": f"In the {brief_name(b.get('name') or '')}",
                    "n": len(mine) + len(worth),
                    "rows": mine,
                    "worth": worth,
                }
            )
    rest = [c for c in rows if c["fp"] not in used]
    if rest:
        groups.append({"title": "Not in a brief", "n": len(rest), "rows": rest, "worth": []})
    out_also = []
    for a in also:
        where = nomoney.get(str(a.get("key") or ""))
        out_also.append(
            {
                **a,
                "label": sweep_text.name_of(a["detector"]),
                "tag": f"In {where} · {ALSO_WORTH}" if where else None,
            }
        )
    return {"groups": groups, "also": out_also}


def detector_groups(
    rv: sv.RunView, rows: list[dict[str, Any]], also: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """The Detectors table in two groups (owner, 20 Dec 2026): Running (ran or partly), each with
    what it found today; Not running (could not run, or not on), each with what it needs."""
    got = figures.found_by_check(rv.shown, also)
    running, off = [], []
    for r in rows:
        row = {**r, "icon": det_icon(r["key"])}
        if r["kind"] in ("on", "partly"):
            n = got.get(r["key"], {})
            f, a = n.get("findings", 0), n.get("also", 0)
            row["today"] = (
                f"{N.count(f)} finding{'s' if f != 1 else ''}"
                if f
                else f"{N.count(a)} also found"
                if a
                else "Nothing today"
            )
            row["got"] = bool(f or a)
            running.append(row)
        else:
            off.append(row)
    return {"running": running, "off": off}


# --- the Detailed Sweep report ------------------------------------------------------------------


def _fp(r: dict[str, Any]) -> str:
    from othor.engine.findings import fingerprint

    return fingerprint(
        SimpleNamespace(  # type: ignore[arg-type]
            detector=r["detector"],
            series=list(r.get("series") or []),
            direction=r.get("direction") or "none",
            entities=list(r.get("entities") or []),
            state_hint=r.get("state_hint") or "assessed",
        )
    )


def _pct(x: Any) -> str:
    """A p or q value in the table: "under 0.1%" below a thousandth, else a percent."""
    if x is None:
        return ""
    d = Decimal(str(x))
    if d < Decimal("0.001"):
        return "under 0.1%"
    return N.show(N.percent(d), decimals=1 if d < Decimal("0.1") else 0)


def _exact(name: str, x: Any) -> str:
    """The stored value on hover: "p = 0.000021", or "p < 0.000001" for a smaller one."""
    if x is None:
        return ""
    d = Decimal(str(x))
    if d < TINY:
        return f"{name} < 0.000001"
    return f"{name} = {format(d.normalize(), 'f')}"


def _part(r: dict[str, Any], names: dict[str, str]) -> str:
    if r.get("breakdown_value"):
        return str(r["breakdown_value"])
    ents = [names.get(e, str(e).replace("_", " ")) for e in (r.get("entities") or [])]
    if not ents:
        return "All"
    more = len(ents) - 2
    return ", ".join(ents[:2]) + (f" and {N.count(more)} more" if more > 0 else "")


def report(rv: sv.RunView, s: Session, settings: Settings) -> dict[str, Any]:
    """The Detailed Sweep report of one run: its header line, the funnel and the stage tables."""
    spec = rv.compiled
    parts = sweep_funnel.split(rv.results)
    c = sweep_funnel.counts(parts)
    c["weighed"] = sweep_funnel.weighed(rv.results, c["together"])
    rec = night_facts.for_run(s, settings, rv.run)
    facts = night_facts.by_fingerprint(rec)
    briefs = rec.get("briefs") or {}
    lead_bid = (rec.get("night") or {}).get("lead_brief")
    lead = briefs.get(lead_bid) or {}
    lead_name = brief_name(lead.get("name") or "") if lead else ""
    found_fps = [_fp(r) for r in parts["found"]]
    in_brief = [fp for fp in found_fps if (facts.get(fp) or {}).get("briefs")]  # facts: rec
    needing, still = night_facts.brief_parts(facts, in_brief)
    top = [fp for fp in (lead.get("items") or [])[:3] if fp in found_fps]
    summ = sv.summary(rv, s)
    names = {k: str(v.get("name", k)) for k, v in (spec.get("metrics") or {}).items()}
    ent_names = names  # an entity's key reads as its name where the spec names it
    words = {f["fingerprint"]: f.get("text") or {} for f in rv.shown}
    rank = {fp: n for n, fp in enumerate(lead.get("items") or [], 1)}
    order = _brief_order(rec)
    brief_of: dict[str, str] = {}
    for fp, x in facts.items():
        mine = [bid for bid in order if bid in (x.get("briefs") or {})]
        if mine:
            brief_of[fp] = str(briefs[mine[0]].get("name") or "")

    def row(r: dict[str, Any], where: str = "", found: bool = False) -> dict[str, Any]:
        fp = _fp(r)
        w = words.get(fp, {}) if found else {}
        return {
            "key": r["detector"],
            "icon": det_icon(r["detector"]),
            "check": sweep_text.name_of(r["detector"]),
            "number": names.get(r["metric"], str(r["metric"]).replace("_", " ").capitalize()),
            "part": _part(r, ent_names),
            "words": w.get("title", "") if found else _reason_words(r, names),
            "where": where,
            "money": w.get("money", "") if found else "",
            "amount": r.get("money") or (r.get("params") or {}).get("moved_money"),
            "p": _pct(r.get("p_value")),
            "q": _pct(r.get("q_value")),
            "p_exact": _exact("p", r.get("p_value")),
            "q_exact": _exact("q", r.get("q_value")),
            "_p": Decimal(str(r["p_value"])) if r.get("p_value") is not None else Decimal(9),
        }

    found_rows = {fp: r for fp, r in zip(found_fps, parts["found"], strict=True)}
    sections = [
        {
            "id": "top",
            "title": f"Reached the {lead_name}" if lead_name else "",
            "desc": f"The lead and the next two items of the {lead_name}",
            "rows": [
                row(
                    found_rows[fp],
                    f"{lead_name} · {_place(rank.get(fp, 0))}",
                    True,
                )
                for fp in top
            ],
        },
        {
            "id": "other",
            "title": "Other findings",
            "desc": "Findings below the top three; the line under each says which brief, if any",
            "rows": [
                row(
                    r,
                    f"In the {brief_name(brief_of[fp])}" if fp in brief_of else "Not in a brief",
                    True,
                )
                for fp, r in found_rows.items()
                if fp not in top
            ],
        },
        {
            "id": "left",
            "title": "Left out by you",
            "desc": "Matched something you told Othor AI, or you snoozed or muted it",
            "rows": [row(r) for r in parts["left"]],
        },
        {
            "id": "same",
            "title": "Already counted in another finding",
            "desc": "The same move, already reported through another number",
            "rows": [row(r) for r in parts["same"]],
        },
        {
            "id": "nofdr",
            "title": f"Didn’t hold after testing all together (q value over {summ['fdr']})",
            "desc": "Strong on its own, but not once every test was weighed together",
            "rows": [row(r) for r in parts["nofdr"]],
        },
        {
            "id": "small",
            "title": "Too small to matter",
            "desc": "A real move, with too little money in it to matter",
            "rows": [row(r) for r in parts["small"]],
        },
        {
            "id": "goal",
            "title": "Where the year will land",
            "desc": "Read by the goal line instead: where the year will land",
            "rows": [row(r) for r in parts["goal"]],
        },
        {
            "id": "nosig",
            "title": "No signal",
            "desc": "Nothing moved beyond what noise alone would give",
            "rows": [row(r) for r in parts["nosig"]],
        },
        {
            "id": "untested",
            "title": "Couldn’t test",
            "desc": "Not tested tonight; the reason is on each row",
            "rows": [row(r) for r in parts["untested"]],
        },
    ]
    for sec in sections:
        if sec["id"] not in ("top",):
            sec["rows"].sort(key=lambda x: x["_p"])
        # a test's money in one unit per table (figure style: one group, one scale)
        if sec["id"] not in ("top", "other"):
            amounts = [
                N.money(Decimal(str(x["amount"]))) if x["amount"] not in (None, "") else None
                for x in sec["rows"]
            ]
            shown = (
                N.group(amounts) if any(a is not None for a in amounts) else ["" for _ in amounts]
            )
            for x, m in zip(sec["rows"], shown, strict=True):
                x["money"] = m
    sections = [x for x in sections if x["rows"] and x["title"]]
    return {
        "counts": c,
        "check": sweep_funnel.check(
            c, figures.tests_in_view(rv.doc, rv.results, spec=spec, scope=rv.view)
        ),
        "line": _line(rv, s, spec, c),
        "funnel": _funnel(
            rv, c, summ, lead_name, len(in_brief), len(top), parts=(len(needing), len(still))
        ),
        "sections": sections,
        "q_text": (
            f"The p value adjusted for testing all {N.count(c['weighed'])} of tonight’s tests at "
            f"once (false discovery rate, Benjamini–Hochberg). A result becomes a finding only "
            f"when its q value is {summ['fdr']} or less."
        ),
        "p_text": P_TEXT,
        "date": rv.run.run_date,
    }


def _place(n: int) -> str:
    """An item's place in its brief: "Lead", "Item 2"."""
    return "Lead" if n == 1 else f"Item {N.show(N.count(n))}"


def _reason_words(r: dict[str, Any], names: dict[str, str]) -> str:
    """A test's line in its table: why a goal or an untested result is there, else nothing (the
    stage says it)."""
    reason = str(r.get("reason") or "")
    if (r.get("slots") or {}).get("kind") == "goal":
        return "Read by the goal line"
    # a number that holds still has no p-value (#306), so it lists under "Couldn't test" too
    if reason and (not r.get("eligible") or reason.startswith("no spread to compare")):
        return fmt.upper_first(reason)
    if reason.startswith("also seen as"):
        home = reason.removeprefix("also seen as ").split(" (")[0]
        return "Seen as " + names.get(home, "another number")
    return ""


def _line(rv: sv.RunView, s: Session, spec: dict[str, Any], c: dict[str, int]) -> str:
    """ "362 tests on 14 numbers · 12 detectors (10 ran) · run 8:30 AM": the tests counted as the
    funnel counts them (the stages add up to the night's sealed count, `check`)."""
    from othor.core.localtime import local_now
    from othor.core.models import Company

    numbers = len(figures.metrics_active(spec, scope=rv.view))
    n = figures.checks(rv.doc.get("coverage", []))
    company = s.scalars(sa.select(Company).where(Company.id == rv.run.company_id)).one()
    start = local_now(company, rv.run.started_at)
    return (
        f"{N.count(c['tested'])} tests on {N.count(numbers)} number{'s' if numbers != 1 else ''} · "
        f"{N.count(n['total'])} detectors ({N.count(n['ran'])} ran) · "
        f"run {fmt.clock(start.time(), on=start.date())}"
    )


def _funnel(
    rv: sv.RunView,
    c: dict[str, int],
    summ: dict[str, Any],
    lead_name: str,
    in_brief: int,
    top: int,
    *,
    parts: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """The funnel's steps (a `funnel` ChartSpec) with each step's words and the chip that opens
    the tests that stopped there."""
    k = N.count
    steps: list[dict[str, Any]] = [
        {
            "key": "tests",
            "label": "All tests",
            "n": c["tested"],
            "sub": "",
            "drop": (c["untested"], f"{k(c['untested'])} couldn’t test", "untested")
            if c["untested"]
            else None,
        },
        {
            "key": "together",
            "label": "Tested for a move",
            "n": c["together"],
            "sub": f"{k(c['goal'])} goal test{'s' if c['goal'] != 1 else ''} set aside: "
            "where the year will land, read by the goal line"
            if c["goal"]
            else "",
            "drop": (c["goal"], f"−{k(c['goal'])} set aside", "goal") if c["goal"] else None,
        },
        {
            "key": "strong",
            "label": "Strong enough on its own",
            "n": c["strong"],
            "sub": "p value under 1%",
            "drop": (c["nosig"], f"−{k(c['nosig'])} no signal", "nosig") if c["nosig"] else None,
        },
        {
            "key": "big",
            "label": "Big enough to matter",
            "n": c["big"],
            "sub": "enough money moved",
            "drop": (c["small"], f"−{k(c['small'])} too small", "small") if c["small"] else None,
        },
        {
            "key": "held",
            "label": "Still held after testing all together",
            "n": c["held"],
            "sub": f"q value ≤ {summ['fdr']} · testing all {k(c['weighed'])} at once",
            "chance": summ.get("chance"),
            "fdr": summ["fdr"],
            "drop": (c["nofdr"], f"−{k(c['nofdr'])} didn’t hold", "nofdr") if c["nofdr"] else None,
        },
        {
            "key": "kept",
            "label": "Not left out by you",
            "n": c["kept"],
            "sub": "",
            "show": f"/sweep?run={rv.run.number}&tab=suppressed" if c["left"] else None,
            "drop": (c["left"], f"−{k(c['left'])} left out by you", "left") if c["left"] else None,
        },
        {
            "key": "findings",
            "label": "Findings",
            "n": c["findings"],
            "sub": "",
            "drop": (c["same"], f"−{k(c['same'])} already counted", "same") if c["same"] else None,
        },
    ]
    if lead_name:
        steps.append(
            {
                "key": "brief",
                "label": "In a brief",
                "n": in_brief,
                # the demo review (owner 21 Dec 2026): its parts, so it reads with Home's cards,
                # which count only the items ("2 needing you, 6 still open")
                "sub": (
                    f"{k(parts[0])} needing you, {k(parts[1])} still open"
                    if parts and parts[1]
                    else ""
                ),
                "drop": (
                    c["findings"] - in_brief,
                    f"−{k(c['findings'] - in_brief)} not in a brief",
                    "other",
                )
                if c["findings"] > in_brief
                else None,
            }
        )
        steps.append(
            {
                "key": "top",
                "label": f"Top of the {lead_name}",
                "n": top,
                "sub": "the lead and the next two",
                "drop": (top, f"See the {k(top)}", "top") if top else None,
            }
        )
    for i, x in enumerate(steps):
        prev = steps[i - 1]["n"] if i else x["n"]
        d = x.get("drop")
        tip = f"{k(x['n'])} tests" if i == 0 else f"{k(prev)} → {k(x['n'])} went on"
        if i and prev > x["n"] and d and not d[1].startswith("See"):
            tip += f" · {k(prev - x['n'])} {d[1].split(' ', 1)[1]}"
        x["tip"] = tip
    spec = ChartSpec(
        id=f"sweep-funnel-{rv.run.number}",
        kind="funnel",
        title="How the night's tests narrowed",
        alt_text=" → ".join(f"{x['label']} {N.show(k(x['n']))}" for x in steps),
        categories=tuple(
            Category(key=x["key"], value=float(x["n"]), role="positive", label=x["label"])
            for x in steps
        ),
    )
    return {"spec": spec, "steps": steps}


def per_check(rows: list[dict[str, Any]]) -> Counter[str]:
    return Counter(r["key"] for r in rows)
