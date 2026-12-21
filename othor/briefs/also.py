# SPDX-License-Identifier: Apache-2.0
"""Brief rules 18 (0.61.0, owner 18 Dec 2026): "Also worth a look", a part of
the brief after its ranked items for what the night found but the ranking leaves out:

- **To confirm:** a finding whose two systems disagree (`needs_confirmation`). The ranking keeps
  it out (`rank.eligible`) because Othor AI can't tell which side is right; here it is a card
  tagged Check this, with its money, and a Confirm step (the Home question).
- **No money linked:** what Sweep › Also found lists (a lead, a pile-up under a limit, an average
  over two groups, `sweep_charts.ALSO`): passed the night's test, but carries no money, so the
  gate (`detect._gate`, "below materiality") never made it a finding.

Every figure is the run's own (the finding's stored words, or `sweep_charts.also_found` from the
stored results, probes and points); the charts are the same ChartSpecs Sweep draws, stored with
the issue as text, so a replay makes the same issue. An issue made by rules 17 has no such part.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from othor.briefs import consequence, rules, scope
from othor.engine import sweep_text
from othor.engine.sweep_text import money_tag

MAX = 3
# a pile-up's plain label elsewhere is "Looks like a data quirk"; on a brief card the check's own
# name says what it found
CARD_LABELS = {"process_artefact": "Pile-up under a limit"}


def items(
    spec: dict[str, Any],
    version: dict[str, Any],
    run_date: dt.date,
    findings: list[dict[str, Any]],
    points: Any,
    also_inputs: dict[str, Any] | None,
    start: int,
) -> list[dict[str, Any]]:
    mine = scope.in_brief(spec, version)
    out: list[dict[str, Any]] = []
    for f in findings:
        if f.get("status") != "open" or f.get("state") != "needs_confirmation" or not mine(f):
            continue
        w = stored_words(f, spec)
        if rules.at_least(19):  # #455: the grey line never says the title again
            w = {**w, "line": card_line(f, spec)}
        out.append(
            {
                "kind": "confirm",
                "fingerprint": f["fingerprint"],
                "detector": f["detector"],
                "metric": f["metric"],
                "label": w.get("label", f["detector"]),
                "state": f["state"],
                "confidence": f.get("confidence"),
                "change": f.get("change", ""),
                "money": money_tag(f),
                "title": w.get("title", ""),
                "line": w.get("line", ""),
                "consequence": consequence.of(f, spec, run_date),
                "chart": waiting_chart(f, also_inputs) or f.get("chart"),
                "rows": None,
                "link": "calc",
                "stale": False,
            }
        )
    if also_inputs:
        from othor.engine import sweep_charts
        from othor.engine.detectors.base import SeriesIndex

        got = sweep_charts.also_found(
            list(also_inputs.get("results") or []),
            spec,
            SeriesIndex(points),
            dict(also_inputs.get("probes") or {}),
        )
        sc = version.get("scope") or {}
        seen = {
            str(p["fingerprint"]): dt.date.fromisoformat(str(p["since"]))
            for p in version.get("previous_also") or []
        }
        for a in got:
            r = next(
                (
                    x
                    for x in also_inputs.get("results") or []
                    if f"{x['detector']}:{'|'.join(x['series'])}" == a["key"]
                ),
                None,
            )
            if r is not None and not scope.finding_in(spec, sc, {**r, "breakdown_value": None}):
                continue
            charts = a.get("charts") or []
            aged: dict[str, Any] = {}
            if rules.at_least(19):  # #455: a card shown again says how long it has been there
                since = min(seen.get(a["key"], run_date), run_date)
                aged = {"change": age_tag(since, run_date), "since": since.isoformat()}
            out.append(
                {
                    "kind": "nomoney",
                    "fingerprint": a["key"],
                    "detector": a["detector"],
                    "metric": (r or {}).get("metric", ""),
                    "label": CARD_LABELS.get(a["detector"])
                    or sweep_text.shown_label(sweep_text.LABELS.get(a["detector"], a["detector"])),
                    "state": "measured",
                    "confidence": None,
                    "change": (r or {}).get("change", "") or "",
                    "money": "No money linked",
                    "title": a["title"],
                    "line": a["line"],
                    "consequence": {"text": ""},
                    "chart": charts[0].to_json() if charts else None,
                    "rows": None,
                    "link": "calc",
                    "stale": False,
                }
                | aged
            )
    out = out[:MAX]
    for k, it in enumerate(out):
        it["rank"] = start + k
    return out


def age_tag(since: dt.date, run_date: dt.date) -> str:
    """A no-money card's tag in the words a finding's says (brief rules 19, #455): "New" the
    first night it is shown, then "Open · day N", day 2 the night after."""
    from othor.engine.findings import open_tag

    return open_tag((run_date - since).days + 1)


def card_line(f: dict[str, Any], spec: dict[str, Any]) -> str:
    """A two-systems card's grey line from brief rules 19 (#455): what the gap is, never the
    title's figure and period again ("₹5.81 L between the two for the last complete week (19
    Oct)" under "… differ by ₹5.81 L for the last complete week (19 Oct)")."""
    return sweep_text.mismatch(f, spec)


def run_names(spec: dict[str, Any]) -> dict[str, str]:
    """Each source of the run in a sentence, from what the run knows (its key and kind,
    `naming.spoken` without the owner's own name): "erp_db" → "the ERP", "sales_dw" → "the sales
    database"; never the key itself (0.53). A page shows the owner's name again at display."""
    from types import SimpleNamespace

    from othor.connectors import naming

    return {
        str(k): naming.spoken(SimpleNamespace(display_name=None, kind=v.get("kind"), name=k))  # type: ignore[arg-type]
        for k, v in (spec.get("sources") or {}).items()
    }


def stored_words(f: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """A two-systems card's words as the issue stores them: the finding's words written again
    with each source in a sentence (`run_names`), so no stored word names a database."""
    with sweep_text.source_names(run_names(spec)):
        return dict(sweep_text.words(f, spec))


BAND = 15  # days in each overdue band
BANDS = 4  # overdue bands before the last, open one ("90+ d" for a 30-day lag)


def _keys_rows(probes: dict[str, Any], key: str, side: str) -> list[Any] | None:
    for p in probes.values():
        for k in p.get("keys") or []:
            if k.get("key") == key and k.get("side") == side:
                return list(k.get("rows") or [])
    return None


def waiting_chart(f: dict[str, Any], also_inputs: dict[str, Any] | None) -> str | None:
    """Chart A (#434, owner 18 Dec 2026): a two-systems finding's records by days waiting since
    their date. Grey: the records with no match yet that aren't due (dated inside the lag, count
    only, from the night's own probe); red: the overdue ones in bands of 15 days, each with its
    count and value; the lag a dashed line between them; empty bands at the right end dropped.
    From the finding's evidence (every record, at most 50) and the stored probe; None when either
    is incomplete (the stored chart then stays)."""
    from decimal import Decimal

    from othor.charts.spec import Annotation, Axis, Category, ChartSpec, Unit
    from othor.core.numbers import N
    from othor.engine.finding_charts import dump

    sl = f.get("slots") or {}
    ev = [e for e in f.get("evidence") or [] if e.get("days") is not None]
    if not ev or len(ev) != int(sl.get("count") or -1) or not also_inputs:
        return None
    probes = dict(also_inputs.get("probes") or {})
    recent = _keys_rows(probes, f["metric"], "left_recent")
    right = _keys_rows(probes, f["metric"], "right")
    if recent is None or right is None:
        return None
    matched = set(right)
    not_due = sum(1 for r in recent if r[0] not in matched)
    lag, noun = int(sl.get("lag_days") or 30), str(sl.get("noun") or "records")
    edges = [lag + BAND * k for k in range(BANDS + 1)]
    bands: list[list[dict[str, Any]]] = [[] for _ in edges]
    for e in ev:
        d = int(e["days"])
        bands[max(k for k, lo in enumerate(edges) if d >= lo) if d >= lag else 0].append(e)
    while len(bands) > 1 and not bands[-1]:  # empty bands at the right end
        bands.pop()
    shown = edges[: len(bands)]
    names = [f"{N.count(lo)}–{N.count(lo + BAND - 1)} d" for lo in shown]
    if len(bands) == len(edges):
        names[-1] = f"{N.count(edges[-1])}+ d"
    values = [
        N.money(sum((Decimal(str(x["value"])) for x in b), Decimal(0))) if b else None
        for b in bands
    ]
    said = N.group(values)
    zero = f"0–{N.count(lag - 1)} d"
    grey = Category(
        zero, float(not_due), "muted", label=N.show(N.count(not_due)) if not_due else None
    )
    red = [
        Category(
            nm, float(len(b)), "negative", label=f"{N.show(N.count(len(b)))} · {v}" if b else None
        )
        for nm, b, v in zip(names, bands, said, strict=True)
    ]
    cats = (grey, *red)
    n = len(ev)
    return dump(
        ChartSpec(
            id=f"waiting:{f['fingerprint']}",
            kind="columns",
            title=f"{noun.capitalize()} with no match, by days waiting",
            unit=Unit("count"),
            x=Axis("category", label="days since their date"),
            categories=cats,
            annotations=(
                Annotation(
                    "vline",
                    at=names[0],
                    value=0.0,
                    label=f"{N.show(N.count(lag))}-day limit",
                    role="negative",
                ),
            ),
            alt_text=(
                f"{N.show(N.count(n))} {noun} with no match past the {N.show(N.count(lag))}-day "
                f"limit; {N.show(N.count(not_due))} not yet due."
            ),
        )
    )
