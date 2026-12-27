# SPDX-License-Identifier: Apache-2.0
"""Draft tools for the chat's answer loop (Chat 2.0, 0.43, part 1): each returns a draft in
`Card.draft` (`othor.chat.tools_registry.Draft`) and writes nothing; only the owner's Apply
writes (`tools_registry.apply_draft`, non-negotiable 6). Every value in a draft is code's: a
goal's target comes from the owner's own digits (`said`), a join's columns are checked against
the catalogue, an answer is read from the owner's words by code. Not listed on MCP (it stays
read-only).

- `draft_goal`: a goal for a number, each month, each quarter, for the year or as a level by a
  date; replaces another goal only when it's named (`replaces`), shown before → after; the same
  pace as a yearly goal said.
- `draft_join`: link a table without a date to one that has it (order_items → orders), and the
  red number through it.
- `answer_question`: Home's Questions for you answered in words (an approval limit, a customer
  list, records that match, key customers)."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlencode

from othor import figures
from othor.briefs.scope import viewer_keeps
from othor.chat import tools_registry as reg
from othor.core import viewing
from othor.ontology import service
from othor.tools import Card, Ctx, Refused

PERIODS = ("month", "quarter", "year", "level")


def _version(ctx: Ctx) -> int:
    return service.current_number(ctx.s)


def _metrics(ctx: Ctx) -> dict[str, dict[str, Any]]:
    return {r.key: dict(r.body) for r in service.active(ctx.s, ["metric"])}


# --- draft_goal ----------------------------------------------------------------------------------

WHY_FLOOR = {
    "month": "A monthly floor turns one year-end check into twelve early ones: a short month "
    "shows in the next morning's brief.",
    "quarter": "A quarterly floor turns one year-end check into four early ones: a short "
    "quarter shows in the next morning's brief.",
}


def _stands(ctx: Ctx, key: str, body: dict[str, Any], unit: str | None) -> str:
    """Where the last full month stands against a monthly goal: "October came in at ₹4.62 Cr,
    below the new floor." From the night's stored series; "" before the first run."""
    from othor.briefs import values
    from othor.tools import answers as A
    from othor.tools.read import _rd

    rd = _rd(ctx)
    if rd.run is None:
        return ""
    e = A._entry(rd, key)
    pts = A._points(rd, key)
    tot = A.series(pts, key, "month", e, run_date=rd.run.run_date)
    if not tot:
        return ""
    last = max(tot)
    v, t = tot[last], Decimal(str(body["target"]))
    most = body.get("direction") == "at_most"
    ok = v <= t if most else v >= t
    where = ("within" if ok else "over") if most else ("above" if ok else "below")
    noun = "limit" if most else "floor"
    return f"{last:%B} came in at {values.text(unit, v)}, {where} the new {noun}."


def _draft_goal(ctx: Ctx, args: dict[str, Any]) -> Card:
    from othor.briefs import values
    from othor.core import fmt
    from othor.ontology import goal_targets as gt
    from othor.ontology.goal_suggest import goal_key, summable

    metrics = _metrics(ctx)
    key = str(args["metric"])
    m = metrics.get(key)
    if m is None or m.get("status", "active") != "active":
        raise Refused(f"{key} isn't one of your numbers")
    said = str(args["said"])
    target_text = str(args["target"])
    digits = re.findall(r"\d+(?:\.\d+)?", target_text)
    said_digits = set(re.findall(r"\d+(?:\.\d+)?", said.replace(",", "")))
    if not digits or not all(d in said_digits for d in digits):
        raise Refused("the target must be the owner's own figure")
    try:
        target = values.parse(m.get("unit"), target_text)
    except (ValueError, InvalidOperation) as e:
        raise Refused("the target isn't a number in this number's unit") from e
    period = str(args.get("period") or "year")
    if period in ("month", "quarter") and not summable(m):
        raise Refused("only a total per period can have a goal each month or quarter")
    fy_start = int(getattr(ctx.company, "fiscal_year_start_month", 4) or 4)
    by = (
        dt.date.fromisoformat(str(args["by"]))
        if args.get("by")
        else gt.fiscal_year_end(ctx.today, fy_start)
    )
    body = {
        "name": str(m.get("name") or key),
        "metric": key,
        "target": format(Decimal(target).normalize(), "f"),
        "direction": str(args.get("direction") or "at_least"),
        "by": by.isoformat(),
        "aggregate": "fiscal_year_total" if period == "year" and summable(m) else "value",
        **({"period": period} if period in ("month", "quarter") else {}),
    }
    from othor.ontology.types import validate_body

    body = validate_body("goal", body)
    gkey = goal_key(key, by, body.get("period"))
    names = {k: str(v.get("name") or k) for k, v in metrics.items()}
    after = gt.goal_text(body, m.get("unit"), names)
    # a member's draft reads their own part's goals only: another's is as if it weren't there
    whole = figures.latest_spec(ctx.s) if viewing.scope() is not None else None
    goals = {
        r.key: dict(r.body)
        for r in service.active(ctx.s, ["goal"])
        if viewer_keeps(whole, "goal", dict(r.body))
    }
    replaces = str(args.get("replaces") or "") or None
    if replaces and replaces not in goals:
        raise Refused(f"there's no goal {replaces}")
    before = gt.goal_text(goals[replaces], m.get("unit"), names) if replaces else ""
    if gkey in goals and gkey != replaces:
        if goals[gkey] == body:
            raise Refused("that goal is already in your Business Model")
        # the same kind of goal on the same number and date: a change of that goal, shown so
        replaces = gkey
        before = gt.goal_text(goals[gkey], m.get("unit"), names)
    changes: list[dict[str, Any]] = [{"op": "put", "type": "goal", "key": gkey, "body": body}]
    if replaces and replaces != gkey:
        changes.append({"op": "retire", "type": "goal", "key": replaces, "body": None})
    touches = []
    rows: list[tuple[str, ...]] = [("Goal", before, after)]
    others = [b for k, b in goals.items() if b.get("metric") == key and k not in (gkey, replaces)]
    unit = m.get("unit")
    year = gt.same_pace(body, others, unit)
    if year is not None:
        touches.append(gt.same_pace_line(body, year, unit))
    # 0.43.2 (1 Dec live check): a goal each month or quarter says its pace against the yearly
    # goal and where the last full month stands against it, all by code
    per = str(body.get("period") or "")
    yearly = year or next(
        (
            b
            for b in others
            if b.get("aggregate") == "fiscal_year_total"
            and not b.get("period")
            and b.get("direction", "at_least") == body.get("direction", "at_least")
        ),
        None,
    )
    if per in gt.PER_YEAR and yearly is not None:
        n = gt.PER_YEAR[per]
        whole_year = values.text(unit, Decimal(body["target"]) * n)
        had = values.text(unit, yearly["target"])
        # 0.43.3 (1 Dec live check): the yearly goal stays, so the pace is a plain comparison
        # ("plain": no before → after, nothing struck through)
        if year is not None:
            rows.append(("Pace", "", f"Same as the yearly {had} goal, checked each {per}", "plain"))
        else:
            rows.append(
                (
                    "Pace",
                    "",
                    f"{whole_year} a year at this pace, against the yearly {had} goal",
                    "plain",
                )
            )
            touches.append(
                f"{values.text(unit, body['target'])} {gt.EACH[per]} comes to {whole_year} over "
                f"the year, against your yearly goal of {values.text(unit, yearly['target'])} to "
                f"{fmt.day_month_year(dt.date.fromisoformat(str(yearly['by'])))}."
            )
    stands = _stands(ctx, key, body, unit) if per == "month" else ""
    if stands:
        touches.append(stands)
    for b in others:
        if b is not year:
            touches.append(f"Your goal stays: {gt.goal_text(b, unit, names)}.")
    lead = f"I'd change {before} to {after}." if before else f"I'd add this goal: {after}."
    d = reg.Draft(
        kind="goal",
        title="Change a goal" if before else "New goal",
        rows=rows,
        lead=lead,
        touches=touches,
        first="Every night from tonight shows how likely you are to reach it.",
        changes=changes,
        version=_version(ctx),
    )
    out = d.as_json()
    if per in WHY_FLOOR:  # the draft card's one line of why (0.43.2)
        out["why_line"] = WHY_FLOOR[per]
    # Edit in place: the goal chat in the panel, the owner's line in the box to reshape
    out["edit_url"] = "/ontology?" + urlencode(
        {"panel": "othor", "subject": "ontology:goal", "edit": "1", "say": said}
    )
    return Card("draft_goal", d.title, draft=out)


reg.register_draft(
    "draft_goal",
    "Drafts a goal for one number from the owner's words: the target exactly as they wrote it, "
    "each month, each quarter, for the year, or a level by a date. Replaces another goal only "
    "when the owner names it (replaces). Nothing changes until the owner applies it.",
    {
        "type": "object",
        "properties": {
            "metric": {"type": "string", "maxLength": 80},
            "target": {"type": "string", "maxLength": 40},
            "said": {"type": "string", "maxLength": 500},
            "period": {"type": "string", "enum": list(PERIODS)},
            "by": {"type": "string", "maxLength": 10},
            "direction": {"type": "string", "enum": ["at_least", "at_most"]},
            "replaces": {"type": "string", "maxLength": 120},
        },
        "required": ["metric", "target", "said"],
        "additionalProperties": False,
    },
    _draft_goal,
)


# --- draft_join ----------------------------------------------------------------------------------


def _draft_join(ctx: Ctx, args: dict[str, Any]) -> Card:
    from othor.chat import joins
    from othor.ontology.compiler.catalog import load_catalog

    cat = load_catalog(ctx.s)
    metric = str(args.get("metric") or "") or None
    j = None
    if args.get("line"):
        j = joins.from_line(cat, str(args["line"]))
    plan = joins.plan_for(ctx.s, metric, cat) if metric else None
    if j is None:
        j = plan
    elif plan is not None and plan.fact == j.fact:
        j = joins.Join(j.source, j.fact, j.joined, j.on, j.date, plan.measure)
    if j is None:
        raise Refused("no two tables to link were found by name")
    changes = joins.changes_for(ctx.s, j, metric if plan is not None else None)
    name = str((_metrics(ctx).get(metric or "") or {}).get("name") or "")
    rows = [("Link", "", j.label())]
    if len(changes) > 1:
        rows.append((name, "Needs a source", f"Computed by {j.date_ref}"))
    d = reg.Draft(
        kind="join",
        title=f"Link {j.fact} to {j.joined}",
        rows=rows,
        lead=f"I'd link {j.fact} to {j.joined} on {j.on[0][0]}"
        + (f", so {name} can be computed." if name and len(changes) > 1 else "."),
        touches=[joins.share_line(j, None)],
        first="Its first figures come from tonight's run." if len(changes) > 1 else "",
        changes=changes,
        version=_version(ctx),
    )
    out = d.as_json()
    out["edit_url"] = "/ontology?" + urlencode(
        {
            "panel": "othor",
            "subject": f"ontology:metric:{metric}" if metric else "ontology",
            "edit": "1",
        }
    )
    return Card("draft_join", d.title, draft=out)


reg.register_draft(
    "draft_join",
    "Drafts a link between a table without a date and one that has it (order_items to orders on "
    "order_id, dated by order_date), and the number waiting on it. Give the number (metric) "
    "and/or the owner's line (line). Nothing changes until the owner applies it.",
    {
        "type": "object",
        "properties": {
            "metric": {"type": "string", "maxLength": 80},
            "line": {"type": "string", "maxLength": 500},
        },
        "additionalProperties": False,
    },
    _draft_join,
)


# --- answer_question -----------------------------------------------------------------------------


def _answer_question(ctx: Ctx, args: dict[str, Any]) -> Card:
    from othor.chat import answer_words, questions

    items = questions.build(ctx.s, ctx.today)
    got = answer_words.read(ctx.s, items, str(args["said"]))
    if got is None:
        raise Refused("that doesn't answer one of the questions waiting")
    changes: list[dict[str, Any]] = []
    rows: list[tuple[str, str, str]] = []
    answered: list[str] = []
    for it in got.items:
        opt = next((o for o in it.get("options") or [] if o.get("key") == questions.TYPED), None)
        if opt is not None and it.get("choice") == questions.TYPED:
            ch = opt["change"]
            changes.append({"op": "put", "type": ch["type"], "key": ch["key"], "body": ch["body"]})
            rows.append((it["text"], "", opt["label"]))
            answered.append(it["id"])
        for r in it.get("records") or []:
            changes.append({"op": "put", **r})
            rows.append((it["text"], "", str(it.get("after") or "")))
    if not changes:
        d = reg.Draft(
            kind="answer",
            title="One more detail",
            lead=got.said,
            ok=False,
            why=got.said,
            version=_version(ctx),
        )
        card = Card("answer_question", d.title, draft=d.as_json())
        card.chips = [
            {"kind": "say", "text": c["say"], "label": c["label"]}
            for c in (got.ask or {}).get("chips") or []
        ][:3]
        return card
    d = reg.Draft(
        kind="answer",
        title="Answers to your questions",
        rows=rows,
        lead=got.said,
        first="Its Sweep checks run from tonight." if answered else "",
        changes=changes,
        version=_version(ctx),
    )
    out = d.as_json()
    out["edit_url"] = "/home?panel=othor&subject=questions&edit=1"
    card = Card("answer_question", d.title, draft=out)
    card.data = {"questions": answered}
    return card


reg.register_draft(
    "answer_question",
    "Records the owner's answer, in their words, to one of Home's Questions for you: an approval "
    "limit, which table is the customer list and which status means active, which records "
    "should match, or their key customers. Nothing changes until the owner applies it.",
    {
        "type": "object",
        "properties": {"said": {"type": "string", "maxLength": 500}},
        "required": ["said"],
        "additionalProperties": False,
    },
    _answer_question,
)
