# SPDX-License-Identifier: Apache-2.0
"""A stored issue and its run's findings as a page, the email and the PDF show them today (fixes
0.42.1, a partner's brief of 27 Nov 2026): a finding's words in text version 2 and the issue's
sentences that repeat them, without running the night again.

Two findings on two parts of one number (a step in Himalayan, another in Ganga) were written with
the same words by text version 1, so a brief showed two items, two Situation sentences and two
actions that read alike; a group gone quiet named the source by its key ("policy_db has no
status…") and its usual gap as "1 → 1 d". The run's stored findings hold what text version 2
needs (the part, the Business Model's words, the slots), so the words are written again from them
by the same functions the run calls (`sweep_text.words`), in the run's own figure style.

Nothing is guessed: each stored sentence is swapped only when the run's own words (text version 1,
the run's brief rules) give it exactly, so a sentence Othor AI reworded, or one a later version
wrote, stays as stored. No number is computed here (rule 1): every figure in the new words is the
finding's stored slot, written by the same formatter. Nothing stored changes: a replay of the run
is the same bytes (rule 2)."""

from __future__ import annotations

import copy
import datetime as dt
import functools
import threading
from contextvars import ContextVar
from typing import Any

from othor.briefs import actions, consequence, rules, title
from othor.core import figtrace, fmt
from othor.engine import sweep_text

# the words text version 2 can change; every other field is the run's (#217: a cross-check's
# reasons name its two sources too)
FIELDS = ("title", "line", "consequence", "why_unseen", "rows", "reasons")


def needs(f: dict[str, Any]) -> bool:
    """Whether today's words can differ from a finding's stored ones: text version 2, or text
    version 7 and figure style 11 (0.49.3: plain words for two numbers that stop moving together,
    no '.0', one figure at both ends said once)."""
    return sweep_text.in_version_2(f) or sweep_text.in_version_7(f)


def _words(
    f: dict[str, Any], spec: dict[str, Any], style: str | None, names: dict[str, str] | None
) -> dict[str, Any]:
    """The finding's words in the run's figure style (`names` None: exactly as the run wrote
    them), or in text version 2 with the sources' own names."""
    from othor.briefs.values import figure_style

    with figure_style(style), sweep_text.chart_tops(_TOPS.get()):
        if names is None:
            return sweep_text.words(f, spec)
        # #253: two figures of one source named by what each is, on a run sealed before too
        with (
            sweep_text.named_parts(True),
            sweep_text.named_sides(True),
            sweep_text.source_names(names),
        ):
            return sweep_text.words(f, spec)


def upgrade(
    f: dict[str, Any], spec: dict[str, Any], style: str | None, names: dict[str, str]
) -> dict[str, Any]:
    """One stored finding with its words in text version 2 where the stored words are the run's
    own (field by field); the finding itself when nothing changes."""
    w = f.get("text")
    if not isinstance(w, dict):
        return f
    if not needs(f):
        return tokens_filled(f)
    old = _words(f, spec, style, None)
    # 0.48 F3: in today's figure style (one figure, one place), the run's own words only where
    # the stored ones are exactly what its sealed style wrote
    new = _words(f, spec, None, names)
    got = dict(w)
    for k in FIELDS:
        if k in w and w[k] == old.get(k) and new.get(k) != old.get(k):
            got[k] = new.get(k)
    q, oq, nq = w.get("question"), old.get("question"), new.get("question")
    if (
        isinstance(q, dict)
        and isinstance(oq, dict)
        and isinstance(nq, dict)
        and q.get("text") == oq["text"] != nq["text"]
    ):
        got["question"] = {**q, "text": nq["text"]}
    if got == w:
        return tokens_filled(f)
    return tokens_filled({**f, "text": got}, w)


def tokens_filled(f: dict[str, Any], stored: dict[str, Any] | None = None) -> dict[str, Any]:
    """A finding with its words' tokens (text version 6, 0.48 F3) written again by today's one
    formatter; a text already written again (`stored` differs) stays as it is."""
    w = f.get("text")
    if not isinstance(w, dict) or not isinstance(w.get("tokens"), dict):
        return f
    got = copy.deepcopy(w)
    figtrace.shown(got, unless_changed=stored if stored is not None else w)
    return f if got == w else {**f, "text": got}


def findings(
    stored: list[dict[str, Any]],
    spec: dict[str, Any],
    style: str | None,
    names: dict[str, str],
    tops: dict[tuple[str, str], Any] | None = None,
) -> list[dict[str, Any]]:
    """`tops`: the night's breach charts' largest figures (`sweep_charts.breach_tops`), so a
    breach's words are written again in one group with its chart (figure style 13)."""
    token = _TOPS.set(dict(tops or {}))
    try:
        return [upgrade(f, spec, style, names) for f in stored]
    finally:
        _TOPS.reset(token)


def night_words(
    s: Any, settings: Any, run: Any, spec: dict[str, Any], style: str | None, names: dict[str, str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """A night's stored findings (by fingerprint) and their words as shown today, made once per
    page (`memo`, keyed by run, figure style, currency and source names): Home, the brief, Sweep
    and the finding panel share them (0.53, speed)."""
    import sqlalchemy as sa

    from othor.core import memo
    from othor.engine.models import Finding

    def make() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        rows = s.scalars(sa.select(Finding).where(Finding.run_id == run.id)).all()
        stored = sorted((dict(r.body) for r in rows), key=lambda f: str(f["fingerprint"]))
        return stored, findings(stored, spec, style, names, night_tops(settings, run, stored))

    key = ("night_words", run.id, style, fmt.currency(), tuple(sorted(names.items())))
    # 0.61 (speed): also kept in this process for the next page (a run's findings never change
    # once sealed), keyed by everything the words read besides the stored rows
    stamp = _sealed_stamp(settings, run)
    full = (*key, render_key(), stamp)

    def kept() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        if stamp is None or figtrace._REC.get() is not None:
            return make()  # no sealed file here, or a recording of what the formatter writes
        got = _WORDS.get(full)
        if got is None:
            got = make()
            with _WORDS_LOCK:
                _WORDS[full] = got
                while len(_WORDS) > WORDS_SIZE:
                    _WORDS.pop(next(iter(_WORDS)))
        return list(got[0]), list(got[1])  # the lists the caller's own; the dicts are never changed

    return memo.get(s, key, kept)


WORDS_SIZE = 64  # nights' words kept in this process (each a few hundred findings at most)
_WORDS: dict[tuple[Any, ...], tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}
_WORDS_LOCK = threading.Lock()


def render_key() -> tuple[Any, ...]:
    """What a finding's words read besides its stored row and the arguments: the formatter's
    render (`fmt.render_key`), the figure style and brief rules in force, the text versions'
    switches, the source names in force and the person's view (a member's part)."""
    from othor.briefs import values
    from othor.core import viewing

    names = sweep_text._SOURCE_NAMES.get()
    return (
        fmt.render_key(),
        values._STYLE.get(),
        rules._RULES.get(),
        figtrace._SIX_PLACES.get(),
        sweep_text._NAMED.get(),
        sweep_text._V3.get(),
        sweep_text._V4.get(),
        sweep_text._V5.get(),
        sweep_text._V6.get(),
        sweep_text._V7.get(),
        tuple(sorted(names.items())) if names else None,
        repr(viewing.scope()),
    )


def _sealed_stamp(settings: Any, run: Any) -> tuple[Any, ...] | None:
    """The run's sealed outputs file where this install keeps it, and its size and time: an
    install's own data folder (a test's copy too) never shares another's kept words. None
    without one."""
    from othor.engine.store import RunFiles

    if settings is None:
        return None
    path = RunFiles(settings.runs_dir(run.company_id), run.id).outputs_json
    try:
        st = path.stat()
    except OSError:
        return None
    return (str(path), st.st_mtime_ns, st.st_size)


def clear_kept() -> None:
    """Forget the kept nights' words (tests; a bench's cold start)."""
    with _WORDS_LOCK:
        _WORDS.clear()


_TOPS: ContextVar[dict[tuple[str, str], Any]] = ContextVar("shown_tops", default={})  # noqa: B039


def night_tops(settings: Any, run: Any, stored: list[dict[str, Any]]) -> dict[tuple[str, str], Any]:
    """The run's breach charts' largest figures, read from its stored results only when one of
    its findings is a forecast breach (`detection.json`)."""
    if not any(f.get("detector") == "forecast_breach" for f in stored):
        return {}
    from othor.engine.store import RunFiles

    path = RunFiles(settings.runs_dir(run.company_id), run.id).outputs / "detection.json"
    return dict(_sealed_tops(str(path))) if path.exists() else {}


@functools.lru_cache(maxsize=64)
def _sealed_tops(path: str) -> dict[tuple[str, str], Any]:
    """A run's `detection.json` is sealed (never written again), so its breach tops are read once
    per process: Home, the brief and Sweep each asked for them on every request (0.52, CI's page
    budget, 7 Dec 2026)."""
    from pathlib import Path

    from othor.engine.store import read_json
    from othor.engine.sweep_charts import breach_tops

    return breach_tops(read_json(Path(path)) or [])


def _ranked(items: list[dict[str, Any]], by: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The issue's ranked findings, as the run ranked them: its items' findings, in order, with
    the tag each item showed."""
    out = []
    for i in items:
        f = by.get(i["fingerprint"])
        if f is None:
            return []
        out.append({**f, "change": i.get("change", f.get("change"))})
    return out


def _first(ranked: list[dict[str, Any]], head: str) -> str:
    drill = ((ranked[0].get("slots") or {}).get("drill") or {}) if ranked else {}
    pause = title.pause_sentence(drill)
    return pause if pause and title.paused_note(drill) not in head else ""


def body(
    stored: dict[str, Any],
    old_findings: list[dict[str, Any]],
    new_findings: list[dict[str, Any]],
    spec: dict[str, Any],
    *,
    style: str | None,
    rules_v: str | None,
) -> dict[str, Any]:
    """A stored issue body with the sentences that repeat its findings' words in text version 2,
    and its Situation saying each sentence once. Each is swapped only when the run's own rules
    give the stored sentence from the run's own words."""
    from othor.briefs.assemble import _rows, once, situation_text
    from othor.briefs.values import figure_style

    old = {f["fingerprint"]: f for f in old_findings}
    new = {f["fingerprint"]: f for f in new_findings}
    changed = {fp for fp, f in new.items() if f is not old.get(fp)}
    b = copy.deepcopy(stored)
    run_date = dt.date.fromisoformat(str(b.get("date"))) if b.get("date") else None
    with figure_style(style), rules.brief_rules(rules_v):
        items_old = [dict(i) for i in b.get("items") or []]
        ranked_old, ranked_new = _ranked(items_old, old), _ranked(items_old, new)
        for i in b.get("items") or []:
            fp = i["fingerprint"]
            o, n = old.get(fp), new.get(fp)
            if o is None or n is None:
                continue
            ot, nt = o.get("text") or {}, n.get("text") or {}
            if fp in changed:
                for k in ("title", "line"):
                    if i.get(k) == ot.get(k):
                        i[k] = nt.get(k, i[k])
                if i.get("rows") is not None and i["rows"] == _rows(ot.get("rows")):
                    i["rows"] = _rows(nt.get("rows"))
            if run_date is not None and i.get("consequence") == consequence.of(
                o, spec, run_date, named=rules.at_least(6)
            ):
                i["consequence"] = consequence.of(n, spec, run_date, named=True)
        items_new = b.get("items") or []
        if ranked_old and not b.get("quiet"):
            head_old = title.lead_headline(ranked_old)
            head_new = title.lead_headline(ranked_new) if b.get("title") == head_old else b["title"]
            if b.get("situation") == situation_text(
                _first(ranked_old, head_old), head_old, ranked_old, items_old
            ):
                b["situation"] = situation_text(
                    _first(ranked_new, head_new), head_new, ranked_new, items_new
                )
            b["title"] = head_new
            ask = b.get("ask") or {}
            q_old = ((ranked_old[0].get("text") or {}).get("question") or {}).get("text")
            q_new = ((ranked_new[0].get("text") or {}).get("question") or {}).get("text")
            if ask.get("text") and ask["text"] == q_old and q_new:
                b["ask"] = {**ask, "text": q_new}
        if b.get("situation"):
            b["situation"] = once(str(b["situation"]))
        for a in b.get("actions") or []:
            fps = a.get("fingerprints") or []
            if (
                a.get("kind") == "finding"
                and fps
                and fps[0] in changed
                and a.get("text") == actions.finding_text(old[fps[0]], spec)
            ):
                a["text"] = actions.finding_text(new[fps[0]], spec)
            for w in a.get("why") or []:
                _retitle(w, old, new, changed)
        for r in b.get("still_open") or []:
            _retitle(r, old, new, changed)
        week = b.get("week") or {}
        for k in ("fixed", "open"):
            for r in week.get(k) or []:
                _retitle(r, old, new, changed)
        _week_line(week, old, new, changed)
    return b


def _week_line(
    week: dict[str, Any],
    old: dict[str, dict[str, Any]],
    new: dict[str, dict[str, Any]],
    changed: set[str],
) -> None:
    """ "Since last week"'s longest-open title, in its line and in the suggestion, as `since_week`
    writes them ("· longest open: {title}, day N"; "…: {title}. Set it aside for a week?")."""
    for key, before, after in (("longest", " · longest open: ", ", day "), ("suggest", ": ", ". ")):
        r = week.get(key) or {}
        fp = r.get("fingerprint")
        if fp not in changed:
            continue
        was = str((old[fp].get("text") or {}).get("title") or "")
        now = str((new[fp].get("text") or {}).get("title") or "")
        if not was or was == now:
            continue
        if key == "longest":
            if r.get("title") == was:
                r["title"] = now
            line = str(week.get("line") or "")
            if before + was + after in line:
                week["line"] = line.replace(before + was + after, before + now + after, 1)
        elif before + was + after in str(r.get("text") or ""):
            r["text"] = str(r["text"]).replace(before + was + after, before + now + after, 1)


def _retitle(
    r: dict[str, Any],
    old: dict[str, dict[str, Any]],
    new: dict[str, dict[str, Any]],
    changed: set[str],
) -> None:
    fp = r.get("fingerprint")
    if fp in changed and r.get("title") == (old[fp].get("text") or {}).get("title"):
        r["title"] = (new[fp].get("text") or {}).get("title", r["title"])


def since(
    b: dict[str, Any],
    stored: list[dict[str, Any]],
    spec: dict[str, Any],
    version: dict[str, Any] | None,
    rules_v: str | None,
) -> None:
    """ "Since yesterday" with good news apart (rules 6), for an issue made by earlier rules: the
    same findings in the brief's scope, counted again only when the run's own rules give the
    stored counts (a Weekly or Monthly issue keeps its own)."""
    from othor.briefs import scope
    from othor.briefs.assemble import _since
    from othor.engine.findings import pattern_of

    if version is None or b.get("period") or not isinstance(b.get("since"), dict):
        return
    if rules_v is not None and rules_v.isdigit() and int(rules_v) >= 6:
        return
    mine = scope.in_brief(spec, version)
    sc = version.get("scope") or {}
    added = set(version.get("pinned") or [])
    found = [
        dict(f)
        for f in stored
        if mine(f) or (added and pattern_of(f) in added and scope.finding_in(spec, sc, f))
    ]
    run_date = dt.date.fromisoformat(str(b["date"]))
    with rules.brief_rules(rules_v):
        was = _since(found, run_date)
    if was == b["since"]:
        with rules.brief_rules(rules.BRIEF_RULES):
            b["since"] = _since(found, run_date)


def load(s: Any, settings: Any, issue: Any) -> dict[str, Any]:
    """One stored issue's body as shown today: its findings' words in text version 2 and the
    sentences that repeat them, the sources named as Data sources names them, good news apart in
    "Since yesterday". Read from the run's stored findings, spec and context; nothing is
    written."""
    import sqlalchemy as sa

    from othor.core import memo
    from othor.engine.models import Run
    from othor.ontology import specs

    stored_body = dict(issue.body or {})
    # Home review #10: the briefs of one night share their run, spec and findings (`memo`)
    run = memo.get(
        s,
        ("run", issue.run_id),
        lambda: s.scalars(sa.select(Run).where(Run.id == issue.run_id)).first(),
    )
    now_cur = company_currency(s, issue.company_id)
    if run is None or settings is None:
        b = copy.deepcopy(stored_body)
        with fmt.money_style(now_cur):
            figtrace.shown(b)
        return b
    spec = memo.get(
        s,
        ("spec", run.spec_id),
        lambda: specs.one(s, run.spec_id).compiled,
    )
    # 0.52 (owner, 7 Dec 2026): the words show in the company's currency as it is now, the one
    # the charts are drawn in at display; the run wrote them in its own (its spec's)
    with fmt.money_style(now_cur):
        return _load(s, settings, issue, stored_body, run, spec, now_cur)


def company_currency(s: Any, company_id: Any) -> str:
    """The company's currency as it is now (Settings); "INR" when it can't be read."""
    import sqlalchemy as sa

    from othor.core import memo
    from othor.core.models import Company

    got = memo.get(
        s,
        ("currency", company_id),
        lambda: s.scalar(sa.select(Company.currency).where(Company.id == company_id)),
    )
    return str(got or "INR")


def run_currency(spec: dict[str, Any]) -> str:
    """The currency a run wrote its words in: its spec's company settings (M15.6)."""
    return str((spec.get("company") or {}).get("currency") or "INR")


def _load(
    s: Any,
    settings: Any,
    issue: Any,
    stored_body: dict[str, Any],
    run: Any,
    spec: dict[str, Any],
    now_cur: str,
) -> dict[str, Any]:

    from othor.core import memo
    from othor.engine.orchestrator import CONTEXT
    from othor.engine.replay import sealed_rules, sealed_style
    from othor.engine.store import RunFiles, read_json

    names = source_names(s, run.company_id)
    style, rules_v = sealed_style(settings, run), sealed_rules(settings, run)

    def night() -> tuple[list[dict[str, Any]], list[dict[str, Any]], Any]:
        stored, new = night_words(s, settings, run, spec, style, names)
        ctx = read_json(RunFiles(settings.runs_dir(run.company_id), run.id).inputs / CONTEXT)
        return stored, new, ctx

    # the night's findings in today's words, once for all its briefs (Home review #10)
    stored, new, context = memo.get(
        s, ("night", run.id, style, tuple(sorted(names.items()))), night
    )
    # 0.48 F3: an issue made by earlier rules shows today's words where its own are exactly
    # what its rules made from the run's stored files (a frozen company never gets a new night)
    first = now_words(
        settings, run, spec, issue, stored_body, style, rules_v, names, currency=now_cur
    )
    b = body(first, stored, new, spec, style=style, rules_v=rules_v)
    version = next(
        (
            v
            for v in (context or {}).get("briefs") or []
            if str(v.get("id")) == str(issue.brief_id)
            and int(v.get("number") or 0) == int(issue.brief_version or 0)
        ),
        None,
    )
    since(b, stored, spec, version, rules_v)
    for i in b.get("items") or []:  # 0.47.1: each check by its plain name ("Step change")
        if i.get("label"):
            i["label"] = sweep_text.shown_label(i["label"])
    # brief rules 18: "Also worth a look" in today's words, as Sweep shows the same findings
    now_by = {f["fingerprint"]: f for f in new or []}
    for i in b.get("also_items") or []:
        if i.get("label"):
            i["label"] = sweep_text.shown_label(i["label"])
        w = (now_by.get(i["fingerprint"]) or {}).get("text") or {}
        if i.get("kind") == "confirm" and w:
            i["title"], i["line"] = w.get("title", i["title"]), w.get("line", i["line"])
            with rules.brief_rules(rules_v):
                if rules.at_least(19):
                    # #455: the card's grey line never says the title again, as it was made
                    from othor.briefs import also

                    i["line"] = also.card_line(now_by[i["fingerprint"]], spec)
            i["label"] = sweep_text.shown_label(w.get("label", i["label"]))
    # 0.48 F3: an issue made from figure style 10 keeps its figures as tokens; each is written
    # again by today's one formatter (a sentence a step above wrote again stays as written)
    figtrace.shown(b, unless_changed=stored_body)
    return b


def prose(s: Any, issue: Any) -> dict[str, Any] | None:
    """The issue's stored prose as shown today: Othor AI's sentences that quote a finding name
    its sources as Data sources names them (#217, `naming.prose`); nothing stored changes."""
    from othor.connectors import naming

    if issue is None:
        return None
    return naming.prose(issue.prose, source_names(s, issue.company_id))


def source_names(s: Any, company_id: Any) -> dict[str, str]:
    """Each source as a sentence says it: the owner's plain name where they gave one (Data
    sources), else its key in plain words ("erp_db" → "the ERP", `naming.spoken`; Home review
    #6, 0.53). One map for every page, the chat's questions and the email, so a finding's title
    and the question that quotes it say a source the same way."""
    from othor.connectors import naming
    from othor.core import memo

    return dict(
        memo.get(s, ("source_names", company_id), lambda: naming.spoken_names(s, company_id))
    )


# --- 0.48 F3: an old issue in today's words, made again from its run's own files ------------------

_MADE: dict[tuple[Any, ...], dict[tuple[str, int], dict[str, Any]]] = {}
_MADE_MAX = 16
_IDS = ("fingerprint", "key", "metric", "id")
_KEEP = frozenset({"tokens", "checks", "prose", "tests", "format"})


def now_words(
    settings: Any,
    run: Any,
    spec: dict[str, Any],
    issue: Any,
    stored: dict[str, Any],
    style: str | None,
    rules_v: str | None,
    names: dict[str, str],
    *,
    currency: str | None = None,
) -> dict[str, Any]:
    """The stored body with each text in today's words (figure style and brief rules) where the
    stored text is exactly what the run's sealed style and rules make from its own files; every
    other text, and every figure, as stored. Nothing is guessed: the issue is made twice from the
    same sealed files by the same function the run calls (`step.make`), once by its own rules
    and once by today's, and a text is swapped only where the stored one equals the first. A run
    already made by today's rules, or one whose files are gone, keeps its body.

    `currency` (0.52, owner 7 Dec 2026): the company's currency now. When it isn't the run's own
    (the owner changed it in Settings), the second make writes in it: stored words that hold no
    token (What's ahead's sentence, its card, the charts stored in the issue) show in the
    currency the page draws in, from the run's own stored values, never a stored figure read
    back."""
    from othor.briefs.values import FIGURE_STYLE

    own_cur = run_currency(spec)
    now_cur = currency or own_cur
    if (style or "1", rules_v or "1") == (FIGURE_STYLE, rules.BRIEF_RULES) and now_cur == own_cur:
        return stored
    key = (str(issue.brief_id), int(issue.brief_version or 0))
    try:
        old = _made(settings, run, spec, names, now=False, currency=own_cur).get(key)
        new = _made(settings, run, spec, names, now=True, currency=now_cur).get(key)
    except Exception:  # a run's files that can't be read again: the stored words stand
        import logging

        logging.getLogger(__name__).exception("an old issue couldn't be made again")
        return stored
    if old is None or new is None:
        return stored
    got = merge(stored, old, new)
    return lead_kept(got, stored, old, new) if isinstance(got, dict) else stored


# the sentences that name an issue's lead or count what it shows (rules 16, 14 Dec 2026)
LEAD_WORDS = ("title", "situation", "ask", "lead", "since", "more_in_sweep", "more")


def lead_kept(
    got: dict[str, Any], stored: dict[str, Any], old: dict[str, Any], new: dict[str, Any]
) -> dict[str, Any]:
    """Today's rules can choose or order a night's items otherwise (rules 16 folds one story on
    two numbers into one item and dates a holding step): the stored items stand, so the
    sentences that name the lead or count what is shown stay the issue's own too, never today's
    words about another item."""

    def order(b: dict[str, Any]) -> list[Any]:
        return [i.get("fingerprint") for i in b.get("items") or []]

    if order(old) == order(new):
        return got
    return {**got, **{k: stored[k] for k in LEAD_WORDS if k in stored}}


def _made(
    settings: Any,
    run: Any,
    spec: dict[str, Any],
    names: dict[str, str],
    *,
    now: bool,
    currency: str | None = None,
) -> dict[tuple[str, int], dict[str, Any]]:
    """Every issue of a run made from its sealed files: by its own rules (`now` False), or by
    today's with each finding's words in today's style (`now` True). Kept for the process and,
    from 0.50.1, in a derived file beside the run (`made_cache`), so a restart, another web
    process or a frozen company's next view reads it instead of making it again."""
    from othor import __version__
    from othor.briefs import made_cache
    from othor.briefs.values import FIGURE_STYLE
    from othor.engine.store import RunFiles

    cur = currency or run_currency(spec)
    other = "" if cur == run_currency(spec) else cur  # in another currency than the run's own
    k = (str(run.id), now, FIGURE_STYLE, rules.BRIEF_RULES, tuple(sorted(names.items())), other)
    got = _MADE.get(k)
    if got is not None:
        return got
    files = RunFiles(settings.runs_dir(run.company_id), run.id)
    dk = made_cache.key(
        run.id, now, FIGURE_STYLE, rules.BRIEF_RULES, names, __version__, currency=other
    )
    got = made_cache.read(files.root, dk)
    if got is None:
        if not files.outputs_json.exists():
            return {}
        with fmt.money_style(cur):
            got = _make(files, run, spec, names, now=now)
        try:
            data = made_cache.encode(dk, got)
        except TypeError:  # not canonical JSON (never expected): kept for the process only
            data = None
        if data is not None:
            # the process keeps what the file holds, so a view reads the same either way
            got = made_cache.decode(data)
            made_cache.write(files.root, dk, data)
    if len(_MADE) >= _MADE_MAX:
        _MADE.pop(next(iter(_MADE)))
    _MADE[k] = got
    return got


def _make(
    files: Any, run: Any, spec: dict[str, Any], names: dict[str, str], *, now: bool
) -> dict[tuple[str, int], dict[str, Any]]:
    """`step.make` on the run's sealed files, as `_made` describes."""
    from contextlib import nullcontext

    from othor.briefs import step
    from othor.briefs.values import figure_style
    from othor.engine.store import read_json, read_points, with_run_inputs
    from othor.engine.sweep_charts import breach_tops

    context = read_json(files.inputs / "context.json") or {}
    found = read_json(files.outputs / "findings.json") or []
    style = None if now else rules.sealed_in(context, "figure_style")
    rules_v = None if now else rules.sealed_in(context, "brief_rules")
    with (
        rules.brief_rules(rules_v),
        figure_style(style),
        sweep_text.source_names(names) if now else nullcontext(),
        sweep_text.chart_tops(breach_tops(read_json(files.outputs / "detection.json") or [])),
    ):
        if now:
            found = [{**f, "text": sweep_text.words(f, spec)} for f in found]
        doc = step.make(
            spec,
            run.run_date,
            {**with_run_inputs(context, files), "also_inputs": step.also_inputs(files)},
            found,
            read_json(files.outputs / "watches.json") or [],
            read_json(files.outputs / "forecasts.json") or {},
            read_points(files.series),
            read_json(files.outputs_json) or {},
        )
    return {(str(i["brief_id"]), int(i["version"])): i["issue"] for i in doc["issues"]}


def needs_making(settings: Any, run: Any, *, currency_moved: bool = False) -> bool:
    """The run's issues are shown in today's words made again (`now_words`): sealed under an
    earlier figure style or earlier brief rules, or (`currency_moved`) its company's currency is
    no longer the one the run wrote in."""
    from othor.briefs.values import FIGURE_STYLE
    from othor.engine.replay import sealed_rules, sealed_style

    style, rules_v = sealed_style(settings, run), sealed_rules(settings, run)
    return currency_moved or (style or "1", rules_v or "1") != (FIGURE_STYLE, rules.BRIEF_RULES)


def made_ready(settings: Any, run: Any, names: dict[str, str], *, currency: str = "") -> bool:
    """Both makes of the run are in its derived files for today's key (`currency`: the second
    make's, when it isn't the run's own)."""
    from othor import __version__
    from othor.briefs import made_cache
    from othor.briefs.values import FIGURE_STYLE
    from othor.engine.store import RunFiles

    root = RunFiles(settings.runs_dir(run.company_id), run.id).root
    keys = [
        made_cache.key(
            run.id,
            now,
            FIGURE_STYLE,
            rules.BRIEF_RULES,
            names,
            __version__,
            currency=currency if now else "",
        )
        for now in (False, True)
    ]
    return made_cache.ready(root, keys)


def warm(
    settings: Any,
    run: Any,
    spec: dict[str, Any],
    names: dict[str, str],
    *,
    currency: str | None = None,
) -> None:
    """Make both of the run's makes now and keep them in its derived files (the worker's warm
    job after a start, `othor.jobs.warm_job`); the second in `currency`, the company's now."""
    _made(settings, run, spec, names, now=False)
    _made(settings, run, spec, names, now=True, currency=currency)


def _ident(x: Any) -> Any:
    return tuple(x.get(k) for k in _IDS) if isinstance(x, dict) else None


def merge(stored: Any, old: Any, new: Any) -> Any:
    """`stored` with each text that equals `old`'s at the same place taken from `new`. Lists are
    walked only when the three hold the same things in the same order (by fingerprint, key,
    metric or id); anything else is kept as stored."""
    if isinstance(stored, str):
        if isinstance(old, str) and isinstance(new, str) and stored == old:
            return new
        return stored
    if isinstance(stored, dict) and isinstance(old, dict) and isinstance(new, dict):
        return {
            k: merge(v, old[k], new[k]) if k in old and k in new and k not in _KEEP else v
            for k, v in stored.items()
        }
    if (
        isinstance(stored, list)
        and isinstance(old, list)
        and isinstance(new, list)
        and len(stored) == len(old) == len(new)
        and all(
            _ident(a) == _ident(b) == _ident(c) for a, b, c in zip(stored, old, new, strict=True)
        )
    ):
        return [merge(a, b, c) for a, b, c in zip(stored, old, new, strict=True)]
    return stored
