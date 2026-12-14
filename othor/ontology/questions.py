# SPDX-License-Identifier: Apache-2.0
"""Rule-based Home questions that come from computed results (docs/04 §10). No model.

`unmapped_plant_questions`: an item code whose prefix isn't in the plant vocabulary lands in the
"Unmapped" bucket; when that is more than the spec's threshold (1%) of a month's revenue, Home
asks which plant the prefix belongs to. One question per prefix (fingerprinted), never repeated.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.events import SYSTEM_ACTOR, record_event
from othor.ontology.models import Question
from othor.ontology.suggest import EXPLAIN, QUESTION


def _fingerprint(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:32]


def unmapped_candidates(
    check: Mapping[str, Any],
    unmapped: Iterable[tuple[dt.date, str, Decimal]],
    totals: Mapping[dt.date, Decimal],
) -> list[dict[str, Any]]:
    """The questions the rule asks, as plain data (no session): the nightly run stores these
    in its outputs, and replay recomputes them."""
    threshold = Decimal(str(check["threshold"]))
    by_prefix: dict[str, list[tuple[dt.date, Decimal, Decimal]]] = {}
    for month, prefix, value in unmapped:
        total = totals.get(month)
        if not total or Decimal(value) <= 0:
            continue
        share = Decimal(value) / Decimal(total)
        if share > threshold:
            by_prefix.setdefault(prefix, []).append((month, Decimal(value), share))
    out: list[dict[str, Any]] = []
    for prefix in sorted(by_prefix):
        months = sorted(by_prefix[prefix])
        worst = max(months, key=lambda x: (x[2], x[0]))
        out.append(
            {
                "fingerprint": _fingerprint("unmapped_plant", check["metric"], prefix),
                "text": check["question"].format(prefix=prefix),
                "why": f"{prefix} items aren't in the plant list, so they can't be split by plant.",
                "unblocks": {"metric": check["metric"], "breakdown": check["breakdown"]},
                "origin": {
                    "rule": "unmapped_plant",
                    "metric": check["metric"],
                    "prefix": prefix,
                    "month": worst[0].isoformat(),
                    "value": str(worst[1]),
                    "share": str(worst[2].quantize(Decimal("0.000001"))),
                },
                "quick_replies": ["Surat", "Coimbatore", "Another plant"],
                "kind": "unmapped_plant",
                "subject": {"metric": check["metric"], "prefix": prefix, "money": str(worst[1])},
                "rank": "5|",
            }
        )
    return out


def _window_text(w: Mapping[str, Any]) -> str:
    from othor.core import fmt

    if w.get("kind") == "annual" and w.get("start") and w.get("end"):
        a = dt.date.fromisoformat(f"2001-{w['start']}")
        b = dt.date.fromisoformat(f"2001-{w['end']}")
        return fmt.day_range(a, b)
    if w.get("kind") == "range" and w.get("start") and w.get("end"):
        return fmt.day_range(dt.date.fromisoformat(w["start"]), dt.date.fromisoformat(w["end"]))
    return ""


def pattern_candidates(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """An unconfirmed known pattern (a proposed shutdown) suppresses nothing until the owner
    confirms it (docs/04 §4): Home asks "same dates every year?"."""
    out: list[dict[str, Any]] = []
    for p in spec.get("suppressions", []):
        if p.get("confirmed", True) or p.get("entity"):
            continue
        name = p.get("short") or p.get("name") or p["key"]
        if not name.lower().startswith("the "):
            name = "the " + name
        # a name that already says its dates ("Surat plant shutdown, 10–24 August") keeps them
        when = "" if any(c.isdigit() for c in name) else _window_text(p.get("window") or {})
        out.append(
            {
                "fingerprint": _fingerprint("pattern", p["key"]),
                "text": f"Is {name} {when} the same every year?".replace("  ", " "),
                "why": "Until you confirm it, Sweep still flags these dates.",
                "unblocks": {"pattern": p["key"]},
                "origin": {"rule": "unconfirmed_pattern", "pattern": p["key"]},
                "quick_replies": ["Yes, every year", "No, the dates change"],
                "kind": "pattern",
                "subject": {"pattern": p["key"]},
                "rank": "3|",
            }
        )
    return out


SCOPE_LIFT = Decimal("1.25")  # a number rising a quarter or more in the dates is suggested
SCOPE_MAX = 8


def scope_suggestions(spec: Mapping[str, Any], p: Mapping[str, Any], points: Any) -> list[str]:
    """The numbers a pattern seems to explain, found by code (#250): active non-snapshot
    metrics whose daily total averages at least SCOPE_LIFT times higher (or lower) on the
    pattern's days than on the others. Largest lift first."""
    from othor.engine.detect import windows

    by: dict[str, list[tuple[dt.date, Decimal]]] = {}
    for pt in points or []:
        if pt.grain == "day" and not pt.breakdown and pt.value is not None:
            by.setdefault(pt.metric, []).append((pt.period, Decimal(pt.value)))
    metrics = spec.get("metrics") or {}
    found: list[tuple[Decimal, str]] = []
    for key in spec.get("order") or []:
        m = metrics.get(key) or {}
        rows = by.get(key) or []
        if m.get("kind") == "snapshot" or len(rows) < 60:
            continue
        years = range(rows[0][0].year - 1, rows[-1][0].year + 1)
        spans = windows(dict(p), years)
        inside = [v for d, v in rows if any(a <= d <= b for a, b in spans)]
        rest = [v for d, v in rows if not any(a <= d <= b for a, b in spans)]
        if len(inside) < 3 or not rest:
            continue
        mi, mr = sum(inside, Decimal(0)) / len(inside), sum(rest, Decimal(0)) / len(rest)
        if mr <= 0 or mi <= 0:
            continue
        lift = max(mi / mr, mr / mi)
        if lift >= SCOPE_LIFT:
            found.append((lift, key))
    return [k for _, k in sorted(found, key=lambda x: (-x[0], x[1]))[:SCOPE_MAX]]


def pattern_scope_candidates(spec: Mapping[str, Any], points: Any = ()) -> list[dict[str, Any]]:
    """A confirmed known pattern that names no numbers and no place covers nothing from 0.45
    (#250): Home asks which numbers it explains, with Othor AI's suggestion found by code."""
    from othor.engine.detect import pattern_rule

    if pattern_rule(dict(spec)) < 2:
        return []
    metrics = spec.get("metrics") or {}
    out: list[dict[str, Any]] = []
    for p in spec.get("suppressions", []):
        if not p.get("confirmed", True) or p.get("metrics") or p.get("plant") or p.get("entity"):
            continue
        name = str(p.get("short") or p.get("name") or p["key"])
        picks = scope_suggestions(spec, p, points)
        names = [str((metrics.get(k) or {}).get("name") or k) for k in picks]
        if names:
            listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
            moves = "it moves" if len(names) == 1 else "they move"
            why = f"Othor AI suggests {listed}: {moves} on these dates."
            replies = ["Yes, these numbers", "Other numbers"]
        else:
            why = "Name the numbers that move on these dates."
            replies = ["Other numbers"]
        out.append(
            {
                "fingerprint": _fingerprint("pattern_scope", p["key"]),
                "text": f"Which numbers does {name[0].lower() + name[1:]} explain?",
                "why": why,
                "unblocks": {"pattern": p["key"]},
                "origin": {"rule": "unscoped_pattern", "pattern": p["key"]},
                "quick_replies": replies,
                "kind": "pattern_scope",
                "subject": {"pattern": p["key"], "metrics": picks},
                "rank": "3|",
            }
        )
    return out


# A detector that could not run for want of an Ontology record (docs/04 "needs" table): one
# question per record kind, in the owner's terms, with one plain line on what the check does
# (v0.12, docs/plans/helpful-questions.md). The count of Sweep tests it blocks stays in
# `unblocks` for the checks strip, not on the question (#33). Suggested answers are found by
# code (`othor.ontology.suggest`) and stored on the question's subject.
NEEDS_QUESTIONS = QUESTION
NEEDS_EXPLAIN = EXPLAIN


def needs_asked(coverage: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    """{need: the detectors that could not run for want of it}."""
    seen: dict[str, list[str]] = {}
    for c in coverage:
        need = c.get("needs") or ""
        if c.get("status") == "could_not_run" and need in NEEDS_QUESTIONS:
            seen.setdefault(need, []).append(str(c.get("detector", "")))
    return {n: sorted(set(d)) for n, d in sorted(seen.items())}


def needs_candidates(
    coverage: Iterable[Mapping[str, Any]],
    suggestions: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """`suggestions[need]`: the finder's part of the subject (cards, what Let Othor AI decide
    picks, or why it can't and the next step)."""
    return [
        {
            "fingerprint": _fingerprint("needs", need),
            "text": NEEDS_QUESTIONS[need],
            "why": NEEDS_EXPLAIN[need],
            "unblocks": {"needs": need, "detectors": dets},
            "origin": {"rule": "detector_needs", "needs": need},
            "quick_replies": ["We don't have this"],
            "kind": "needs",
            "subject": {
                "needs": need,
                "detectors": dets,
                **dict((suggestions or {}).get(need) or {}),
            },
            "rank": "4|",
        }
        for need, dets in needs_asked(coverage).items()
    ]


def refresh_needs(s: Session, candidates: Iterable[Mapping[str, Any]]) -> int:
    """Tonight's suggestions on the needs questions still waiting (open or set aside), and the
    v0.12 wording on ones raised before it. A waiting draft or an answer is left as it is."""
    n = 0
    for c in candidates:
        if c.get("kind") != "needs":
            continue
        q = s.scalars(sa.select(Question).where(Question.fingerprint == c["fingerprint"])).first()
        if q is None or q.status not in ("open", "skipped") or q.draft:
            continue
        sub = {**(q.subject or {}), **dict(c["subject"])}
        if sub != q.subject or q.text != c["text"] or q.why != c["why"]:
            q.subject, q.text, q.why = sub, c["text"], c["why"]
            n += 1
    return n


def raise_questions(s: Session, candidates: Iterable[Mapping[str, Any]]) -> list[Question]:
    """Store the candidates not asked before (one per fingerprint, never repeated). A finding's
    question still waiting takes tonight's wording (fixes 0.42.1: a fix to the words reaches the
    questions already on Home and in the Business Model document); an answered one keeps its."""
    created: list[Question] = []
    for c in candidates:
        fp = c["fingerprint"]
        have = s.scalars(sa.select(Question).where(Question.fingerprint == fp)).first()
        if have is not None:
            if (
                have.status in ("open", "skipped")
                and (have.origin or {}).get("rule") == "finding"
                and (c.get("origin") or {}).get("rule") == "finding"
            ):
                _reword(have, c)
            continue
        q = Question(
            text=c["text"],
            why=c["why"],
            unblocks=dict(c["unblocks"]),
            origin=dict(c["origin"]),
            quick_replies=list(c["quick_replies"]),
            fingerprint=fp,
            kind=c.get("kind", "other"),
            subject=dict(c["subject"]) if c.get("subject") else None,
            rank_key=c.get("rank", ""),
        )
        s.add(q)
        s.flush()
        record_event(
            s,
            actor=SYSTEM_ACTOR,
            action="question.raised",
            object_type="question",
            object_id=q.id,
            after={"text": q.text, "origin": q.origin},
        )
        created.append(q)
    return created


def _reword(q: Question, c: Mapping[str, Any]) -> None:
    """The waiting question's text, reason, replies and sides as tonight's candidate has them
    (the subject's sides and the replies change together, so a reply still finds its side)."""
    new = {
        "text": c["text"],
        "why": c["why"],
        "quick_replies": list(c["quick_replies"]),
        "subject": dict(c["subject"]) if c.get("subject") else q.subject,
    }
    if all(getattr(q, k) == v for k, v in new.items()):
        return
    for k, v in new.items():
        setattr(q, k, v)


def unmapped_plant_questions(
    s: Session,
    check: Mapping[str, Any],
    unmapped: Iterable[tuple[dt.date, str, Decimal]],
    totals: Mapping[dt.date, Decimal],
) -> list[Question]:
    """`unmapped`: (month, prefix, value) from the check's SQL; `totals`: the metric's value per
    month. Returns the questions created now (existing ones aren't created again)."""
    return raise_questions(s, unmapped_candidates(check, unmapped, totals))


def refresh_goal_question(s: Session, candidate: dict[str, Any] | None, has_goals: bool) -> None:
    """0.28 (M28.2): "What are you aiming for this year?" holds tonight's suggestion while it
    waits; it closes once the company has a goal, and opens again when every goal is removed."""
    from othor.ontology.goal_suggest import KIND

    rows = s.scalars(sa.select(Question).where(Question.kind == KIND)).all()
    for q in rows:
        if has_goals and q.status in ("open", "skipped"):
            q.status, q.answer_text = "answered", "A goal was added"
        elif not has_goals and candidate is not None and q.fingerprint == candidate["fingerprint"]:
            if q.status == "answered":
                q.status, q.answer_text = "open", None
            if q.status in ("open", "skipped"):
                q.subject = dict(candidate["subject"])
