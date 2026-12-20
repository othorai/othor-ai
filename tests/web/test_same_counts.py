# SPDX-License-Identifier: Apache-2.0
"""One figure, one place (0.48 F2): on the sample company's 1 Nov night, every page that shows a
count shows the same number, and it is `othor.figures`' number.

Home, Sweep (and its history), the Morning Brief list and an issue, the Business Model and
System Health are rendered; the counts are read from their visible text: tests run, open
findings, checks that ran, numbers (metrics), to review, watching, recipients. Before 0.48 Home
said "10 of the 11 checks" beside Sweep's "10 / 12", and an issue's since line said "4 new"
beside its own New box's 9. Needs `make dev && make seed`.
"""

from __future__ import annotations

import html
import re
import uuid

import sqlalchemy as sa

from othor import figures
from othor.core.tenancy import tenant_scope
from othor.engine.models import Run
from othor.engine.store import RunFiles, read_json
from othor.ontology.models import Spec
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import night  # noqa: F401


def _text(page: str) -> str:
    """The page's visible words, one element per line (scripts, styles and drawings out)."""
    t = re.sub(r"<script.*?</script>|<style.*?</style>|<svg.*?</svg>", " ", page, flags=re.S)
    t = re.sub(r"<[^>]+>", "\n", t)
    return "\n".join(x for x in (html.unescape(y).strip() for y in t.split("\n")) if x)


def _all(pattern: str, text: str) -> list[int]:
    got = [int(m.replace(",", "")) for m in re.findall(pattern, text)]
    assert got, pattern
    return got


def _one(pattern: str, text: str) -> int:
    got = set(_all(pattern, text))
    assert len(got) == 1, (pattern, got)
    return got.pop()


def test_every_page_shows_the_same_counts(night):  # noqa: F811
    env, h, cid, rid, svc = night
    get = {}
    for key, path in {
        "home": "/home",
        "sweep": "/sweep",
        "report": "/sweep/report",
        "history": "/sweep/history",
        "briefs": "/brief",
        "ontology": "/ontology",
        "lights": "/home?panel=lights",
    }.items():
        r = env.client.get(h + path)
        assert r.status_code == 200, path
        get[key] = r.text
    bid = re.search(r'href="/brief/([0-9a-f-]{36})"', get["briefs"])
    assert bid
    get["issue"] = env.client.get(f"{h}/brief/{bid.group(1)}?view=full").text
    text = {k: _text(v) for k, v in get.items()}

    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        spec = dict(s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one().compiled)
        doc = (read_json(RunFiles(svc.settings.runs_dir(cid), rid).outputs_json) or {})["sweep"]
        tests = figures.tests_of_run(svc.settings, run)
        checks = figures.checks(doc["coverage"])
        review = figures.to_review(s)
        watching = len(figures.watching(s, doc))
        recipients = figures.recipients(s, uuid.UUID(bid.group(1)))
    from othor.web import sweep_view as sv

    with svc.sf() as s, tenant_scope(cid):
        rv = sv.load(s, svc.settings, run, run.run_date)
        assert rv is not None
        found = rv.counts["findings"]

    # tests run: the Detailed Sweep report (0.61.0), the brief list's (i), Sweep's history
    assert tests > 0
    assert _one(r"([\d,]+) tests on \d+ numbers", text["report"]) == tests
    assert _one(r"· ([\d,]+) tests ·", text["briefs"]) == tests
    assert _all(r"#0002 · nightly\n([\d,]+)", text["history"])[0] == tests

    # open findings: Sweep's tab and total, Home's Sweep box, System Health
    assert found > 0
    assert _one(r"Findings · ([\d,]+)", text["sweep"]) == found
    assert _one(r"Findings\n([\d,]+)\n", text["report"]) == found
    assert _one(r"Sweep\s*· ([\d,]+) found", text["home"]) == found
    assert _one(r"([\d,]+) findings open in all", text["lights"]) == found

    # checks that ran, of how many: Sweep's strip, System Health, Home's Intelligence
    # only checks that are switched on (owner, 4 Dec 2026): no External Signals here
    assert (checks["ran"], checks["total"]) == (10, 11)
    # Sweep's Detectors table (0.61.0: Running and Not running) and the report's line
    assert _one(r"Running · (\d+)", text["sweep"]) == checks["ran"]
    assert _one(r"Detectors\n· (\d+)", text["sweep"]) == checks["total"]
    m = re.search(r"(\d+) detectors \((\d+) ran\)", text["report"])
    assert m and (int(m[2]), int(m[1])) == (checks["ran"], checks["total"])
    assert _one(r"(\d+) of \d+ checks ran", text["lights"]) == checks["ran"]
    assert _one(r"\d+ of (\d+) checks ran", text["lights"]) == checks["total"]
    title = re.search(r"Intelligence means (\d+) of the (\d+) checks", get["home"])
    assert title and (int(title[1]), int(title[2])) == (checks["ran"], checks["total"])
    pct = figures.share(checks["ran"], checks["total"])
    assert f'aria-label="Intelligence at {pct}%"' in get["home"]

    # numbers: computed every night (Sweep, System Health, the level checklist), and listed
    # with those waiting for a source (the Numbers tab)
    active, waiting = figures.metrics_active(spec), figures.metrics_waiting(spec)
    assert active and waiting
    assert _one(r"tests on (\d+) numbers", text["report"]) == len(active)
    assert _one(r"All (\d+) numbers computed", text["lights"]) == len(active)
    assert _one(r"Core numbers defined right\n· (\d+) numbers", text["ontology"]) == len(active)
    m = re.search(r"(\d+) numbers · (\d+) need a source", text["ontology"])
    assert m and (int(m[1]), int(m[2])) == (len(figures.metrics_listed(spec)), len(waiting))

    # to review: the Business Model's tab
    assert review > 0
    assert _one(r"To review · (\d+)", text["ontology"]) == review

    # watching: Sweep's tab, the level checklist
    assert watching > 0
    assert _one(r"Watching · (\d+)\n", text["sweep"]) == watching
    assert _one(r"Watches\n· (\d+) watch", text["ontology"]) == watching

    # recipients: the brief list's card, Home's brief cards
    assert recipients > 0
    assert _one(r"(\d+) recipients?\b", text["briefs"]) == recipients
    assert _one(r"to (\d+) recipients?\b", text["home"]) == recipients

    # an issue's since line says what its boxes say
    since = re.search(r"Since yesterday\n(\d+) new", text["issue"])
    box = re.search(
        r"(?:Every finding this brief covers|The items above and those still open).*?\nNew\n(\d+)",
        text["issue"],
        re.S,
    )
    assert since and box and since[1] == box[1]
