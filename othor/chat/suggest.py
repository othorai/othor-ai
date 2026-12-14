# SPDX-License-Identifier: Apache-2.0
""" "Try asking" (Chat 2.0, 0.43; docs/plans/chat-2.0.md 6c, 6d "What code picks"): three
questions picked by code from last night's results, then one help question.

- A night with findings: the top open findings as Sweep ranks them (new first, then by money),
  worded from their stored titles ("<title>: what's behind it?"), after "What should I look at
  first today?".
- A night that found nothing: the ordinary picture's questions, and the goals when there are any.
- No run yet (setup just finished): questions about the setup instead.

Never a model's words, never a figure that isn't in a stored result (a title's figures are the
night's own). Read from the database only: no source, no model, no file."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal, InvalidOperation
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core import features

LOOK_FIRST = "What should I look at first today?"
QUIET = ("Which number moved most last week?", "How did last week compare with the week before?")
GOALS = "Am I on track for my goals?"
NO_RUN = (
    "What will tonight's run check?",
    "Which numbers did you set up for me?",
    "Is my Business Model complete?",
)
# Chat 2.5 brings the help index; until then one fixed help question per edition
HELP_BRIEF = "How do I add someone to a brief?"
HELP_SOURCE = "How do I add another source?"
ENDINGS = ("what's behind it?", "should I worry?")

# "Or ask me to" on the first visit: three capability chips, each a question that starts its flow
CAPABILITIES = (
    ("Explain a finding", "Explain my top finding from last night.", "findings"),
    ("Draft a goal", "Help me set a goal for one of my numbers.", "flag"),
    ("Show me around", "Show me around Othor AI.", "help"),
)


def _money(v: Any) -> Decimal:
    try:
        return Decimal(str(v or 0))
    except InvalidOperation:
        return Decimal(0)


def _open_titles(s: Session, run: Any, today: dt.date, n: int) -> list[tuple[str, bool]]:
    """(title, good news) of the night's open findings, as Sweep orders them; snoozed and muted
    ones left out."""
    return [(t, good) for t, _l, _fp, good in _open_rows(s, run, today, n)]


def _open_findings(s: Session, run: Any, today: dt.date, n: int) -> list[tuple[str, str, bool]]:
    """(title, its stored line, good news) of the night's open findings, as Sweep orders them;
    snoozed and muted ones left out. Both are the night's own words, their figures computed."""
    return [(t, line, good) for t, line, _fp, good in _open_rows(s, run, today, n)]


def _endings(found: list[Any]) -> list[str]:
    """Each finding's question ending, in turn; never "should I worry?" on good news (#312.7:
    "Truck fill … should I worry?" was offered when truck fill had improved)."""
    out: list[str] = []
    for i, row in enumerate(found):
        end = ENDINGS[i % len(ENDINGS)] if i < len(ENDINGS) else ENDINGS[0]
        out.append(ENDINGS[0] if row[-1] and end == ENDINGS[1] else end)
    return out


def _open_rows(s: Session, run: Any, today: dt.date, n: int) -> list[tuple[str, str, str, bool]]:
    """(title, line, fingerprint, good news) of the night's open findings, as `_open_findings`."""
    from othor.engine import holds
    from othor.engine.models import Finding

    snoozes, mutes = holds.active(s, today)
    held = {x["fingerprint"] for x in snoozes} | {
        x["fingerprint"] for x in mutes if x.get("fingerprint")
    }
    rows = [
        r
        for r in s.scalars(
            sa.select(Finding).where(Finding.run_id == run.id, Finding.status == "open")
        )
        if r.fingerprint not in held
    ]
    rows.sort(key=lambda r: (r.change != "New", -_money(r.money), r.fingerprint))
    from othor.briefs import shown_issue
    from othor.briefs.scope import viewer_keeps
    from othor.ontology.models import Spec

    spec = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).first()
    names = shown_issue.source_names(s, run.company_id)
    from othor.briefs.rank import good_news

    out: list[tuple[str, str, str, bool]] = []
    for r in rows:
        f = dict(r.body or {})
        if not viewer_keeps(spec.compiled if spec else None, "finding", f):
            continue  # a member's own findings only (0.49)
        if spec is not None and names:  # the sources' own names, as Sweep shows them (0.42.1)
            f = shown_issue.upgrade(f, spec.compiled, None, names)
        text = f.get("text") or {}
        title = str(text.get("title") or "").strip().rstrip(".")
        if title and all(title != row[0] for row in out):
            line = first_sentence(str(text.get("line") or ""))
            out.append((title, line, str(r.fingerprint), good_news(f)))
        if len(out) == n:
            break
    return out


def _norm(text: str) -> str:
    return " ".join(str(text or "").replace("’", "'").lower().split()).rstrip(".?! ")


def asked_finding(s: Session, today: dt.date, question: str) -> str | None:
    """#260 (0.46): the finding one of Othor AI's own questions is about ("<title>: what's
    behind it?" or "…: should I worry?", as "From last night" offers them), its fingerprint; None
    for any other question. Matched on the title as the pill shows it (the sources' plain names),
    or as stored, so code can answer it without a model."""
    from othor.briefs.shown_issue import source_names
    from othor.connectors import naming

    q = _norm(question)
    head = next((q[: -len(_norm(e))].rstrip(": ") for e in ENDINGS if q.endswith(_norm(e))), "")
    run = latest_run(s) if head else None
    if run is None:
        return None
    names = source_names(s, run.company_id)
    for title, _line, fp, _good in _open_rows(s, run, today, 1000):
        if head in (_norm(title), _norm(naming.shown(title, names))):
            return fp
    return None


def first_sentence(text: str) -> str:
    """A stored line's first sentence, without its full stop (a quiet line under a question)."""
    import re

    one = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0] if text.strip() else ""
    return one.rstrip(".")


# 0.43.2: New chat's "From last night, worth asking": the quiet line under each question
LOOK_FIRST_LINE = "Last night's findings, in order of what's at stake"
GOALS_LINE = "Where each goal is heading, from last night's results"
QUIET_LINES = {
    QUIET[0]: "Every number's change on the week before",
    QUIET[1]: "Last week against the week before, number by number",
}
NO_RUN_LINES = {
    NO_RUN[0]: "The checks set up for tonight",
    NO_RUN[1]: "The numbers in your Business Model",
    NO_RUN[2]: "What is confirmed and what still needs you",
}


def worth_asking(s: Session, today: dt.date) -> list[dict[str, str]]:
    """Up to four questions from last night's results, each one the chat answers, each with a
    quiet line built from what the night stored (a finding's own line, figures computed). Never
    a help question (0.43.2, 1 Dec live check: "How do I add someone to a brief?" was offered
    and couldn't be answered); the setup questions only before the first run."""
    run = latest_run(s)
    if run is None:
        return [{"text": q, "line": NO_RUN_LINES[q]} for q in NO_RUN]
    found = _open_findings(s, run, today, 3)
    out = [
        {"text": f"{t}: {end}", "line": line or "From last night's Sweep"}
        for (t, line, _good), end in zip(found, _endings(found), strict=False)
    ]
    extra: list[tuple[str, str]] = []
    if len(found) > 1:
        extra.append((LOOK_FIRST, LOOK_FIRST_LINE))
    if _has_goals(s):
        extra.append((GOALS, GOALS_LINE))
    extra += [(q, QUIET_LINES[q]) for q in QUIET]
    for q, line in extra:
        if len(out) >= 4:
            break
        out.append({"text": q, "line": line})
    return out[:4]


def _has_goals(s: Session) -> bool:
    from othor.ontology import service

    return bool(service.active(s, ["goal"]))


def help_question() -> str:
    return HELP_BRIEF if features.BRIEFS else HELP_SOURCE


def latest_run(s: Session) -> Any:
    """The last run that ran the checks (as Home's `latest_run`)."""
    from othor.engine.models import DETECTING_KINDS, Run

    return s.scalars(
        sa.select(Run)
        .where(Run.status.in_(("done", "partial")), Run.kind.in_(DETECTING_KINDS))
        .order_by(Run.number.desc())
        .limit(1)
    ).first()


def try_asking(s: Session, today: dt.date) -> list[str]:
    """Three questions from last night, then one help question (four in all)."""
    run = latest_run(s)
    if run is None:
        return [*NO_RUN, HELP_SOURCE]
    titles = _open_titles(s, run, today, 2)
    picked: list[str] = []
    if titles:
        picked.append(LOOK_FIRST)
        picked += [f"{t}: {end}" for (t, _g), end in zip(titles, _endings(titles), strict=False)]
    if len(picked) < 3:
        extra = [*QUIET, *([GOALS] if _has_goals(s) else [])]
        if picked:  # one finding only: the goals before the ordinary picture
            extra = [*([GOALS] if _has_goals(s) else []), *QUIET]
        for q in extra:
            if len(picked) == 3:
                break
            if q not in picked:
                picked.append(q)
    return [*picked, help_question()]
