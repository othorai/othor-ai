# SPDX-License-Identifier: Apache-2.0
"""One night facts record (0.51 "Night facts", owner 6 Dec 2026): what a night says about each
finding and about itself, made once from the run's own files, and read by every page, email, PDF
and tool. None of them works out a finding's tag, its age, a count or which item leads again.

Why: each page worked these out on its own and they disagreed. The brief's headline said "Still
open, day 56" over an item tagged Better (#315); Home's hero, the brief's headline, the brief card
and Big Picture each led with a different item (#308); a story told by a breakdown first and by
the total from the next night read "Open · day 2" on its seventh night (#296); a finding folded
into another and back read New again (#317 b); "Since yesterday: 1 new" sat over a page with no
New item (#317 c); the headline's "largest for 19 days" beside the action plan's "Still open · 18
days" (#317 e). `tests/guards/test_one_fact.py` fails when a page works one of these out again;
`tests/web/test_same_facts.py` renders every surface of the sample night and checks they agree.

Two parts, both pure (same files, same bytes; no model, rule 4):

- **Each finding's facts** (`finding_facts`), made before the night's briefs and applied to the
  findings they read (`apply`), so a brief and the record can't differ: its tag (New, Worse,
  Better, Came back, Still open, Closed), the first night it was seen, the nights it has been
  open, the money at stake and the night before's, and what changed since then. They are the
  engine's (`findings.build`) with two corrections the engine's fingerprint can't see: a finding
  that absorbed one open the night before (the total telling what a breakdown told yesterday)
  keeps that one's first night and is tagged against its money (#296), and one folded into
  another the night before that stands on its own again came back (#317 b).
- **The record** (`record`), made after the briefs: each finding's company rank and its place in
  each brief (an item, or the "Still open" line), each brief's lead, items and since counts, and
  the night's counts (open, new, closed, checks on and ran, tests).

It is stored with the run (`outputs/facts.json`, its hash in outputs.json) by brief rules 13 and
replay makes it again byte for byte. A night sealed before has none: it is made at display from
the run's sealed files (its issues made again by today's rules, as 0.48 re-made old words), and
nothing stored is edited (`for_run`)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

FILE = "facts.json"
VERSION = 1
RULES = 13  # the brief rules that make and store the record (`othor.briefs.rules`)

NEW, WORSE, BETTER, BACK, STILL, CLOSED = (
    "New",
    "Worse",
    "Better",
    "Came back",
    "Still open",
    "Closed",
)
TAGS = (NEW, WORSE, BETTER, BACK, STILL, CLOSED)
# a tag that says the finding changed tonight: one of these leads the brief (the lead rule)
CHANGED = (NEW, WORSE, BACK, BETTER)
LIVE = ("open", "snoozed", "muted")
MOVED = Decimal("0.10")  # Worse or Better: the money moved by more than this (findings.MOVED)


# --- tags -------------------------------------------------------------------------------------


def tag_of(change: str | None) -> str | None:
    """The record's tag for an engine change word (`findings.build`); None for a finding that
    left without closing (covered by a known pattern, folded into another)."""
    c = str(change or "")
    if c in (NEW, WORSE, BETTER):
        return c
    if c.startswith(BACK):
        return BACK
    if c.startswith("Open"):
        return STILL
    if c == "Resolved":
        return CLOSED
    return None


def change_word(tag: str | None, nights: int) -> str:
    """The words a tag is shown in, everywhere (the brief's item, Sweep, the email): "New",
    "Worse", "Better", "Came back", "Open · day 7", "Resolved"."""
    if tag == STILL:  # as the engine writes it (`findings._tag`), so a night's bytes stay
        return f"Open · day {int(nights)}"
    if tag == CLOSED:
        return "Resolved"
    return str(tag or "")


def _money(v: Any) -> Decimal:
    try:
        return Decimal(str(v)) if v not in (None, "") else Decimal(0)
    except ArithmeticError:
        return Decimal(0)


def _moved(before: Any, now: Any) -> str:
    a, b = _money(before), _money(now)
    if a and b > a * (1 + MOVED):
        return WORSE
    if a and b < a * (1 - MOVED):
        return BETTER
    return STILL


def _first(f: Mapping[str, Any]) -> str:
    fs = f.get("first_seen")
    return str((fs.get("date") if isinstance(fs, Mapping) else fs) or "")


def _home_of(m: Mapping[str, Any], found: list[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The open finding a merged one was folded into (`findings._left`): by its fingerprint, or
    by the "metric (detector)" the detection named (`detect._dedupe`), on the total or the same
    part."""
    into = (m.get("merged") or {}).get("fingerprint")
    if into:
        return next((f for f in found if f["fingerprint"] == into), None)
    named = str((m.get("merged") or {}).get("as") or "")
    for f in found:
        if f"{f.get('metric')} ({f.get('detector')})" != named:
            continue
        if f.get("breakdown_value") in (None, m.get("breakdown_value")):
            return f
    return None


# --- each finding's facts ---------------------------------------------------------------------


def _folded_before(history: Mapping[str, Any] | None) -> dict[str, str]:
    """#337 (brief rules 15): the findings whose last row in the stored nights (`history`, the
    context's brief history, a run input) is folded into another, by fingerprint, with their
    first night. A folded finding is carried only while its own check still says so, so one
    whose check went quiet for a few nights was gone from the night before when it came back
    on its own, and read New again."""
    if not history:
        return {}
    from othor.briefs import rules

    if not rules.at_least(15):
        return {}
    last: dict[str, str] = {}
    for n in sorted(history.get("nights") or [], key=lambda n: str(n.get("date") or "")):
        for r in n.get("rows") or []:
            last[str(r[0])] = str(r[1])
    meta = history.get("meta") or {}
    return {
        fp: str((meta.get(fp) or {}).get("first_seen") or "")
        for fp, st in last.items()
        if st == "merged"
    }


def _tells_its_story(m: Mapping[str, Any], home_first: str) -> bool:
    """#388 (brief rules 17): a finding takes the age of one folded into it only when it began
    the night that one was folded in (a total that tells what a breakdown told, #296). Folded
    into a finding already open on its own (New on 1 Dec, another folded in on 2 Dec), or carried
    over from a fold before the finding began, it keeps its own age: "day 2", not "day 7"."""
    folded_on = str((m.get("merged") or {}).get("date") or "")
    return not folded_on or folded_on == home_first


def finding_facts(
    findings: list[dict[str, Any]],
    previous: list[dict[str, Any]],
    run_date: dt.date,
    history: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Each finding's facts tonight, by fingerprint (see the module's words). `previous`: the
    findings the night compared with (the context's `previous_findings`); `history`: the stored
    nights (the context's `history`), for a finding folded into another before last night."""
    from othor.briefs import rules

    day = run_date.isoformat()
    prev = {str(p["fingerprint"]): p for p in previous}
    folded_before = _folded_before(history)
    live = [f for f in findings if f.get("status") in LIVE]
    # the findings folded into each live one, and whether each was live the night before
    folded: dict[str, list[Mapping[str, Any]]] = {}
    for m in findings:
        if m.get("status") != "merged":
            continue
        home = _home_of(m, live)
        if home is not None:
            folded.setdefault(str(home["fingerprint"]), []).append(m)
    out: dict[str, dict[str, Any]] = {}
    for f in findings:
        fp = str(f["fingerprint"])
        tag = tag_of(f.get("change"))
        if tag is None:
            continue
        first = _first(f) or day
        own_first = first
        before = prev.get(fp)
        was = before if before is not None and before.get("status") in LIVE else None
        money_before: Any = was.get("money") if was is not None else None
        if f.get("status") in LIVE:
            if tag == NEW and before is not None and before.get("status") == "merged":
                # folded into another finding the night before, on its own again (#317 b)
                tag, first = BACK, _first(before) or first
            elif tag == NEW and before is None and fp in folded_before:
                # folded into another some nights ago and gone quiet since (#337)
                tag, first = BACK, folded_before[fp] or first
            for m in sorted(folded.get(fp, []), key=lambda x: str(x["fingerprint"])):
                span = (m.get("merged") or {}).get("open_from") or _first(m)
                if rules.at_least(17) and not _tells_its_story(m, own_first):
                    span = None  # #388: folded into a finding already open on its own
                if span and str(span) < first:
                    first = str(span)
                mb = prev.get(str(m["fingerprint"]))
                if tag == NEW and mb is not None and mb.get("status") in LIVE:
                    # it tells what a finding open last night told (#296): its age and its money
                    tag, money_before = _moved(mb.get("money"), f.get("money")), mb.get("money")
            nights = (run_date - dt.date.fromisoformat(first)).days + 1
        else:
            nights = int(f.get("days_open") or 0)
        one: dict[str, Any] = {
            "tag": tag,
            "status": str(f.get("status") or ""),
            "first_night": first,
            "nights_open": nights,
            "money": None if f.get("money") is None else str(f.get("money")),
        }
        if money_before is not None:
            one["money_before"] = str(money_before)
        if tag == CLOSED:
            one["closed"] = str((f.get("resolved") or {}).get("date") or "")
        out[fp] = one
    return out


def apply(
    findings: list[dict[str, Any]], facts: Mapping[str, Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The findings with their facts' tag, first night and nights open, as everything after the
    facts reads them (the briefs, the record, the pages). A finding whose facts are the engine's
    is the same dict; nothing stored is changed."""
    out = []
    for f in findings:
        x = facts.get(str(f["fingerprint"]))
        if x is None:
            out.append(f)
            continue
        word = change_word(x["tag"], x["nights_open"])
        if x["tag"] == BACK and str(f.get("change") or "").startswith(BACK):
            word = str(f["change"])
        fs = f.get("first_seen")
        got = dict(f)
        if word != f.get("change"):
            got["change"] = word
        if x["first_night"] != _first(f):
            got["first_seen"] = {
                **(fs if isinstance(fs, Mapping) else {}),
                "date": x["first_night"],
            }
        if f.get("status") in LIVE and int(f.get("days_open") or 0) != x["nights_open"]:
            got["days_open"] = x["nights_open"]
        out.append(got if got != f else f)
    return out


# --- the lead ---------------------------------------------------------------------------------


def choose_lead(ranked: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, bool]:
    """The one lead rule (#315, #308): the highest-ranked item that changed tonight (New, Worse,
    Came back or Better: Better leads when it is the night's biggest change, owner 6 Dec 2026)
    leads; when none changed, the top item does ("Still open, day N"). Good news never leads
    while an item with money at risk is in the brief (brief rules 7). Returns (the lead, whether
    it changed tonight)."""
    if not ranked:
        return None, False
    from othor.briefs.rank import good_news

    pool = ranked
    if any(not good_news(f) for f in ranked):
        pool = [f for f in ranked if not good_news(f)]
    for f in pool:
        if tag_of(f.get("change")) in CHANGED:
            return f, True
    return pool[0], False


# --- the record -------------------------------------------------------------------------------


def _default_brief(issues: list[Mapping[str, Any]], briefs: list[Mapping[str, Any]]) -> str | None:
    ids = [str(i["brief_id"]) for i in issues]
    for v in briefs:
        if v.get("default") and str(v.get("id")) in ids:
            return str(v["id"])
    return ids[0] if ids else None


def night_counts(
    findings: list[Mapping[str, Any]], facts: Mapping[str, Mapping[str, Any]], run_date: dt.date
) -> dict[str, int]:
    """The night's counts by tag, as sealed (the owner's holds applied later, by the pages that
    count with them: `figures.finding_counts`)."""
    day = run_date.isoformat()
    open_ = [f for f in findings if f.get("status") == "open"]
    tags = [(facts.get(str(f["fingerprint"])) or {}).get("tag") for f in open_]
    return {
        "open": len(open_),
        "new": tags.count(NEW),
        "worse": tags.count(WORSE),
        "better": tags.count(BETTER),
        "came_back": tags.count(BACK),
        "still_open": tags.count(STILL),
        "closed": sum(
            1
            for f in findings
            if f.get("status") == "resolved" and (f.get("resolved") or {}).get("date") == day
        ),
    }


def tag_counts(findings: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Open findings by their tag (the findings as a page shows them: `shown`, holds applied):
    new · worse · better · came back · still open · open. System Health and the tools count
    with this, as the record's night counts do."""
    tags = [tag_of(f.get("change")) for f in findings]
    return {
        "new": tags.count(NEW),
        "worse": tags.count(WORSE),
        "better": tags.count(BETTER),
        "came_back": tags.count(BACK),
        "still_open": tags.count(STILL),
        "open": len(tags),
    }


def record(
    run_date: dt.date,
    findings: list[dict[str, Any]],
    facts: Mapping[str, Mapping[str, Any]],
    issues: list[Mapping[str, Any]],
    briefs: list[Mapping[str, Any]],
    sweep: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The night's record. `findings`: tonight's (facts applied), in the engine's order (open
    first, the most money first: Sweep's rank); `issues`: the brief step's [{brief_id, version,
    issue}]; `briefs`: the brief versions the night made them by (the context's); `sweep`: the
    run's sweep document (its coverage and tests)."""
    from othor import figures

    rank = {
        str(f["fingerprint"]): n
        for n, f in enumerate((f for f in findings if f.get("status") == "open"), 1)
    }
    place: dict[str, dict[str, Any]] = {}
    per_brief: dict[str, Any] = {}
    for one in issues:
        bid, body = str(one["brief_id"]), one["issue"]
        items = [str(i["fingerprint"]) for i in body.get("items") or []]
        still = [str(r["fingerprint"]) for r in body.get("still_open") or []]
        for n, fp in enumerate(items, 1):
            place.setdefault(fp, {})[bid] = {"item": n}
        for n, i in enumerate(body.get("items") or [], 1):  # rules 16: riding with item n
            for a in i.get("also") or []:
                place.setdefault(str(a["fingerprint"]), {})[bid] = {"item": n}
        for fp in still:
            place.setdefault(fp, {})[bid] = {"still_open": True}
        lead = body.get("lead") or (items[0] if items else None)
        per_brief[bid] = {
            "name": str((body.get("brief") or {}).get("name") or ""),
            "lead": lead,
            "lead_tag": (facts.get(str(lead)) or {}).get("tag") if lead else None,
            "items": items,
            "still_open": still,
            "since": {str(k): int(v) for k, v in (body.get("since") or {}).items()},
            "more_in_sweep": int(body.get("more_in_sweep") or 0),
            "quiet": bool(body.get("quiet")),
        }
    rows = []
    for f in findings:
        fp = str(f["fingerprint"])
        x = facts.get(fp)
        if x is None:
            continue
        row = {"fingerprint": fp, **x}
        if fp in rank:
            row["rank"] = rank[fp]
        if fp in place:
            row["briefs"] = place[fp]
        row["changed"] = _changed(x)
        rows.append(row)
    lead_brief = _default_brief(issues, briefs)
    lead = (per_brief.get(lead_brief) or {}).get("lead") if lead_brief else None
    cov = (sweep or {}).get("coverage") or []
    return {
        "version": VERSION,
        "date": run_date.isoformat(),
        "findings": rows,
        "briefs": per_brief,
        "night": {
            "lead": lead,
            "lead_brief": lead_brief,
            "counts": night_counts(findings, facts, run_date),
            "checks": figures.checks(cov) if cov else {},
            "tests": figures.tests_run(sweep),
        },
    }


def _changed(x: Mapping[str, Any]) -> dict[str, Any]:
    """What changed since the night before, in values (the words are the pages')."""
    tag = x.get("tag")
    if tag == NEW:
        return {"what": "first seen"}
    if tag == BACK:
        return {"what": "came back"}
    if tag == CLOSED:
        return {"what": "closed"}
    out: dict[str, Any] = {"what": "money" if tag in (WORSE, BETTER) else "nothing"}
    if x.get("money_before") is not None:
        out["money"] = [x["money_before"], x.get("money")]
    return out


# --- the night's files ------------------------------------------------------------------------


def make(
    run_date: dt.date,
    context: Mapping[str, Any],
    findings: list[dict[str, Any]],
    issues: list[Mapping[str, Any]],
    sweep: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The record from what the brief step read and made (`findings` as stored)."""
    facts = finding_facts(
        findings, list(context.get("previous_findings") or []), run_date, context.get("history")
    )
    return record(
        run_date,
        apply(findings, facts),
        facts,
        issues,
        list(context.get("briefs") or []),
        sweep,
    )


def from_files(files: Any, run_date: dt.date, issues: list[Mapping[str, Any]]) -> dict[str, Any]:
    """The record of a run from its sealed files and the issues made from them."""
    from othor.engine.store import read_json

    return make(
        run_date,
        read_json(files.inputs / "context.json") or {},
        read_json(files.outputs / "findings.json") or [],
        issues,
        (read_json(files.outputs_json) or {}).get("sweep"),
    )


def summary(rec: Mapping[str, Any]) -> dict[str, Any]:
    """The record's line in outputs.json: its hash, so the run's output hash covers it."""
    from othor.engine.ledger import sha
    from othor.ontology.compiler.api import canonical

    return {"hash": sha(canonical(dict(rec)).encode()), "version": VERSION}


# --- reading it (the pages) -------------------------------------------------------------------

_MEMO: dict[tuple[str, int, str], dict[str, Any]] = {}
_MEMO_MAX = 32


def for_run(s: Any, settings: Any, run: Any, *, briefs: bool = True) -> dict[str, Any]:
    """A run's record: the stored one, or for a night sealed before 0.51, made from its sealed
    files with its issues as today's rules make them (`shown_issue._made`, kept on disk). Empty
    for no run, or one with no files. `briefs` False: a page that reads only each finding's facts
    (Sweep) never makes an old night's issues again; its brief places and lead are then empty."""
    if run is None or settings is None:
        return {}
    from othor.briefs import rules
    from othor.engine.store import RunFiles, read_json

    files = RunFiles(settings.runs_dir(run.company_id), run.id)
    k = (str(run.id), VERSION + (0 if briefs else 1000), rules.BRIEF_RULES)
    got = _MEMO.get(k)
    if got is not None:
        return got
    got = read_json(files.outputs / FILE)
    if got is None:
        if not files.outputs_json.exists():
            return {}
        got = _remade(s, settings, run, files) if briefs else from_files(files, run.run_date, [])
    if len(_MEMO) >= _MEMO_MAX:
        _MEMO.pop(next(iter(_MEMO)))
    _MEMO[k] = got
    return got


def _remade(s: Any, settings: Any, run: Any, files: Any) -> dict[str, Any]:
    import sqlalchemy as sa

    from othor.briefs import shown_issue
    from othor.ontology.models import Spec

    issues: list[dict[str, Any]] = []
    row = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).first()
    if row is not None and str(run.kind) in ("nightly", "dry", "rerun"):
        try:
            made = shown_issue._made(
                settings, run, row.compiled, shown_issue.source_names(s, run.company_id), now=True
            )
        except Exception:  # files that can't be made again: the findings' facts alone
            import logging

            logging.getLogger(__name__).exception("an old night's record couldn't be made")
            made = {}
        issues = [
            {"brief_id": bid, "version": ver, "issue": body}
            for (bid, ver), body in sorted(made.items())
        ]
    return from_files(files, run.run_date, issues)


def by_fingerprint(rec: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(r["fingerprint"]): dict(r) for r in rec.get("findings") or []}


def brief_parts(
    facts: Mapping[str, Mapping[str, Any]], fps: list[str]
) -> tuple[list[str], list[str]]:
    """Of the findings `fps` that reached a brief, those that are an item of one (needing you)
    and those only under its "Also still open" (the demo review, owner 21 Dec 2026: the Sweep
    report's "In a brief · 2 needing you, 6 still open", read from the night's facts)."""
    needing, still = [], []
    for fp in fps:
        places = (facts.get(fp) or {}).get("briefs") or {}
        if not places:
            continue
        if any("item" in (x or {}) for x in places.values()):
            needing.append(fp)
        else:
            still.append(fp)
    return needing, still


def fact(rec: Mapping[str, Any], fp: Any) -> dict[str, Any] | None:
    """One finding's facts in the record, or None."""
    for r in rec.get("findings") or []:
        if str(r["fingerprint"]) == str(fp):
            return dict(r)
    return None


def word(rec: Mapping[str, Any], f: Mapping[str, Any]) -> str:
    """A finding's tag in words, from the record (its stored change word when the record has
    none: a finding covered or folded)."""
    x = fact(rec, f.get("fingerprint"))
    if x is None:
        return str(f.get("change") or "")
    if x["tag"] == BACK and str(f.get("change") or "").startswith(BACK):
        return str(f["change"])
    return change_word(x["tag"], x["nights_open"])


def shown(rec: Mapping[str, Any], findings: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Findings as a page shows them: each with the record's tag, first night and nights open
    (`apply` with the stored facts). Findings the record doesn't name stay as they are."""
    facts = {
        str(r["fingerprint"]): {k: r[k] for k in ("tag", "first_night", "nights_open") if k in r}
        for r in rec.get("findings") or []
    }
    return apply(list(findings), facts) if facts else list(findings)


def lead(rec: Mapping[str, Any], brief_id: Any = None) -> str | None:
    """The fingerprint that leads a brief (None: the night's, its default brief's)."""
    if brief_id is None:
        return (rec.get("night") or {}).get("lead")
    return ((rec.get("briefs") or {}).get(str(brief_id)) or {}).get("lead")


def counts(rec: Mapping[str, Any]) -> dict[str, int]:
    return dict((rec.get("night") or {}).get("counts") or {})


def items_in(rec: Mapping[str, Any], brief_id: Any) -> list[str]:
    return list(((rec.get("briefs") or {}).get(str(brief_id)) or {}).get("items") or [])
