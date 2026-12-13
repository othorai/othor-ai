# SPDX-License-Identifier: Apache-2.0
"""Plain words (non-negotiable 10, owner 16 Nov 2026): visible copy uses plain words; a
data-science term lives behind an (i) or in a provenance panel. Started with the Discover 2.0
dashboard (0.29): every text the board computes for the page, the write-up's template, and the
dashboard macros' own words. Text behind an (i) (`info`, `other_info`), provenance (`ref`) and
charts' specs are not visible copy and are not checked. Other screens join as they're reworded."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
TERMS = re.compile(
    r"\b(band|variance|std|deviation|regression|p-value|quantiles?|percentiles?|z-score|"
    r"DSO|confidence interval|sigma|ETS|outliers?|changepoint|median|mean|stochastic)\b",
    re.I,
)
HIDDEN = {
    "key",
    "info",
    "other_info",
    "ref",
    "chart",
    "spark",
    "keys",
    "view",
    "hash",
    "run",
    "facts",
}
TEMPLATES = [
    ROOT / "othor" / "web" / "templates" / "components" / "dashboard.html",
    ROOT / "othor" / "web" / "templates" / "components" / "summary.html",  # Summary 1.1
    ROOT / "othor_ee" / "discover" / "templates" / "discover" / "group.html",
    ROOT / "othor" / "web" / "templates" / "components" / "audit.html",  # Audit log (0.35)
    ROOT / "othor" / "web" / "templates" / "sweep" / "smaller.html",  # Smaller changes (0.42)
    ROOT / "othor_ee" / "members" / "templates" / "members" / "people_tab.html",  # People (#126)
    # External Signals 2.0 step 2: Add a signal and the metric panel's outside numbers
    ROOT / "othor_ee" / "external_signals" / "templates" / "components" / "outside.html",
    ROOT / "othor_ee" / "external_signals" / "templates" / "external_signals" / "metric_panel.html",
    # the finding panel review (owner, 7 Dec 2026): the finding panel, its Data Spy tabs and the
    # forecast panels (their method behind "In detail ›", filled from Python, not template text)
    ROOT / "othor" / "web" / "templates" / "sweep" / "_panel.html",
    ROOT / "othor" / "web" / "templates" / "components" / "weather.html",
    ROOT / "othor_ee" / "data_spy" / "templates" / "data_spy" / "_tab.html",
    ROOT / "othor_ee" / "data_spy" / "templates" / "components" / "data_spy.html",
]


def _texts(x: Any, key: str = "") -> list[tuple[str, str]]:
    if key in HIDDEN:
        return []
    if key == "made" and isinstance(x, list):  # [title, text, info]: the info is behind an (i)
        return [t for row in x for t in _texts(list(row[:2]), "made_row")]
    if isinstance(x, str):
        return [(key, x)]
    if isinstance(x, dict):
        return [t for k, v in x.items() for t in _texts(v, str(k))]
    if isinstance(x, list | tuple):
        return [t for v in x for t in _texts(v, key)]
    return []


def offenders(texts: list[tuple[str, str]]) -> list[str]:
    return [f"{k}: {t}" for k, t in texts if TERMS.search(t)]


def test_the_dashboards_words_are_plain() -> None:
    pytest.importorskip("othor_ee")
    from othor_ee.discover import board, summary
    from othor_ee.tests.test_discover_board import _inputs

    b = board.board(_inputs())
    texts = _texts({k: v for k, v in b.items() if k not in ("facts",)})
    texts += _texts(summary.template(b))
    assert offenders(texts) == []


def test_the_dashboard_templates_words_are_plain() -> None:
    jinja = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.S)
    tags = re.compile(r"<[^>]+>")
    bad = []
    for p in TEMPLATES:
        if not p.exists():  # the open core has no othor_ee: its templates aren't there to check
            continue
        text = tags.sub(" ", jinja.sub(" ", p.read_text()))
        for m in TERMS.finditer(text):
            bad.append(f"{p.relative_to(ROOT)}: {m.group(0)}")
    assert bad == []


def test_the_guard_sees_a_term() -> None:
    assert offenders([("sub", "Days to pay, within the forecast band")]) != []
    assert offenders([("sub", "Days to pay, within its usual range")]) == []


def test_the_audit_logs_words_are_plain() -> None:
    """0.35: every sentence, kind and filter the Audit log shows."""
    from othor.audit import view, words

    texts = [("sentence", s) for _, s in words.WORDS.values()]
    texts += [("family", s) for _, s in words.FAMILIES.values()]
    texts += [("kind", label) for _, label in words.KINDS]
    texts += [("range", label) for _, label in view.RANGES]
    texts += [("who", label) for _, label in view.WHO_GROUPS]
    assert offenders(texts) == []


# Connectors Set 1 and Another system (API), 1 Dec 2026: the connect panels' visible words. An
# API's own nouns (endpoint, data selector, cursor, paginator…) live behind an (i) only.
CONNECT_TERMS = re.compile(
    r"\b(endpoints?|data[ _]selector|cursor|paginat\w*|primary key|offset|bearer|"
    r"header link|json path|dlt|incremental)\b",
    re.I,
)
CONNECT_TEMPLATES = [
    ROOT / "othor" / "web" / "templates" / "sources" / "_sql_form.html",
    ROOT / "othor_ee" / "api_source" / "templates" / "api_source" / "_form.html",
    ROOT / "othor_ee" / "api_source" / "templates" / "api_source" / "_describe.html",
    ROOT / "othor_ee" / "api_source" / "templates" / "api_source" / "panel.html",
    ROOT / "othor_ee" / "api_source" / "templates" / "api_source" / "add_kind.html",
]


def _visible_strings(text: str) -> list[str]:
    """Words a page shows: text between tags, and the quoted phrases macros are given, except
    an (i)'s text (`info(text=…)`) and comments."""
    text = re.sub(r"\{#.*?#\}", " ", text, flags=re.S)
    text = re.sub(r'info\(text="[^"]*"', "info(", text)
    out = re.findall(r'"([^"{}<>]*\s[^"{}<>]*)"', text)  # phrases with a space
    plain = re.sub(r"\{\{.*?\}\}|\{%.*?%\}|<[^>]+>", " ", text, flags=re.S)
    return [*out, plain]


def test_the_connect_panels_words_are_plain() -> None:
    bad = []
    for p in CONNECT_TEMPLATES:
        if not p.exists():
            continue
        for s in _visible_strings(p.read_text()):
            bad += [f"{p.relative_to(ROOT)}: {m.group(0)}" for m in CONNECT_TERMS.finditer(s)]
    try:
        from othor_ee.api_source import routes, runner
    except ImportError:
        pass
    else:
        for label in [t for _v, t in routes.AUTH_OPTIONS + routes.PAGER_OPTIONS]:
            bad += [f"options: {m.group(0)}" for m in CONNECT_TERMS.finditer(label)]
        for msg in runner.MESSAGES.values():
            bad += [f"messages: {m.group(0)}" for m in CONNECT_TERMS.finditer(msg)]
    assert bad == []


# 0.49.3 (#295): the Morning Brief's tiles, a finding's words and its chart's labels. The measure
# behind "moved together" lives in the finding's provenance, never in its words or chart.
BRIEF_TERMS = re.compile(r"\b(band|correlation|correlated|r)\b", re.I)


def _brief_offenders(texts: list[tuple[str, str]]) -> list[str]:
    return [f"{k}: {t}" for k, t in texts if TERMS.search(t) or BRIEF_TERMS.search(t)]


def test_the_briefs_tiles_say_their_usual_range_in_plain_words() -> None:
    from othor.briefs import tiles
    from tests.unit.briefs.test_tiles import RUN, SPEC, _months, _rec

    pts = _months("net_revenue", [45e6] * 11 + [46_200_000])
    texts = []
    for lo, hi in ((46_728_592, 49e6), (4e7, 45_700_000), (4e7, 5e7)):
        t = tiles.tile(
            SPEC, "net_revenue", pts, [_rec("net_revenue", "2026-10-01", lo, hi)], [], RUN
        )
        assert t is not None
        texts.append(("comparison", t["comparison"]["text"]))
    short = tiles.tile(SPEC, "net_revenue", pts[-3:], [], [], RUN)
    assert short is not None
    texts.append(("comparison", short["comparison"]["text"]))
    assert _brief_offenders(texts) == []


def test_findings_and_their_charts_say_moved_together_in_plain_words() -> None:
    import json

    from othor.engine import finding_charts as fc
    from othor.engine import sweep_text
    from tests.unit.engine.test_pair_chart_v2 import SPEC as PAIR_SPEC
    from tests.unit.engine.test_pair_chart_v2 import _finding, _series

    fix = json.loads((ROOT / "tests/unit/engine/fixtures/findings_1nov.json").read_text())
    texts = []
    for f in fix["findings"]:
        w = sweep_text.words(f, fix["spec"])
        texts += [(k, w[k]) for k in ("title", "line") if isinstance(w.get(k), str)]
    for version in ("1", "2"):
        chart = fc.load(fc.build(_finding(version), _series(), PAIR_SPEC))
        texts += [("label", a.label) for a in chart.annotations if a.label]
        texts.append(("alt_text", chart.alt_text))
    assert _brief_offenders(texts) == []


# 0.50 (#295's principle everywhere): a forecast's 80% interval is its "likely range" on every
# goal row, outlook line, weather line, Sweep status and Dashboards goal card; "band" is a
# provenance word only.
BAND = re.compile(r"\bbands?\b", re.I)


def test_no_band_in_goal_outlook_weather_or_sweep_words() -> None:
    from othor.briefs import outlook, weather
    from othor.briefs.assemble import goal_lines
    from othor.engine import sweep_text
    from othor.web.ontology_view import goal_track
    from tests.unit.briefs.test_goal_line import SPEC as GOAL_SPEC
    from tests.unit.briefs.test_goal_line import _g

    texts = [g["text"] for g in goal_lines(GOAL_SPEC, ["fy27_net_revenue"], [_g()])]
    texts += [g["text"] for g in goal_lines(GOAL_SPEC, ["fy27_net_revenue"], [_g(probability=5)])]
    texts.append(goal_track("At risk", _g(), {}, "inr", "600000000"))
    texts += [outlook._line(k) for k in outlook.LINES]
    texts += [weather._line(k) for k in weather.LINES]
    texts += [weather.rule(k, weather.settings({})) for k in weather.RULES]
    texts += list(sweep_text.RESULT_WORD.values()) + list(sweep_text.CATCHES.values())
    texts += list(sweep_text.TESTED.values())
    # a stored line from a run sealed before figure style 11, as today's pages show it
    for old in (
        "Net revenue likely ₹2 L short of plan (80% band ₹1–3 L) · in 9 days.",
        "Too uncertain to call · bands too wide this far out",
        "The band is ₹4–10 Cr wide; it narrows as more weeks of data come in.",
        "Even at the top of its band, net revenue reaches ₹220 Cr against the ₹240 Cr goal.",
        "Net revenue fell. Running above its forecast band.",
    ):
        texts.append(outlook.plain_line(old))
    # a template's {band} slot is a name in code, not a word on screen
    bad = [t for t in texts if BAND.search(re.sub(r"\{\w+\}", "", t))]
    assert bad == []


def test_the_dashboards_goal_card_says_likely_range() -> None:
    pytest.importorskip("othor_ee")
    from othor.briefs import values

    assert values.likely_range("37–50 d") == "likely range 37–50 d"
    with values.figure_style("10"):  # a run sealed before keeps its words
        assert values.likely_range("37–50 d") == "80% band 37–50 d"


def test_the_forecast_panels_keep_the_method_behind_in_detail() -> None:
    """The finding panel review (item 15): the method (ETS), its parameters, the spec version and
    the run sit in `prov_detail`, opened by "In detail ›"; the rows shown at once are plain."""
    src = (ROOT / "othor" / "web" / "weather_view.py").read_text()
    week = src[src.index("        prov = [") : src.index("        detail = [")]
    assert "Weeks of history" in week and not TERMS.search(week) and "Run #" not in week
    for key in ('("Method"', '("Parameters"', '("Spec version"', '("Run"'):
        assert key not in week, key
    assert 'r[0] != "In detail"' in src and src.count('"prov_detail"') >= 2
    tpl = (ROOT / "othor" / "web" / "templates" / "components" / "weather.html").read_text()
    assert "In detail ›" in tpl and "prov_detail" in tpl


def test_the_trial_emails_words_are_plain() -> None:
    """0.57: the founder's emails to a trial, every key, in plain words."""
    from othor.core.config import Settings
    from othor.mail.nurture_emails import KEYS, SAMPLE_KEYS, Facts, nurture_email

    st = Settings(_env_file=None, nurture_from="founder@indigothread.example")  # type: ignore[call-arg]
    f = Facts(company="Co", name="Rahul", stop_url="https://othor.ai/s", end_date="15 Dec 2026",
              purge_date="14 Jan 2027", url="https://co-1.othor.ai", tests="294",
              bill="2¢")  # fmt: skip
    texts = []
    for k in KEYS + SAMPLE_KEYS:  # the trial track and the sample track (13 Dec 2026)
        m = nurture_email(k, f, to="a@b.example", settings=st)
        texts += [("subject", m.subject), ("text", m.text)]
    assert offenders(texts) == []


def test_the_trial_started_emails_words_are_plain() -> None:
    """0.58: the trial-started email, in plain words."""
    from othor.core.config import Settings
    from othor.mail.messages import trial_started

    st = Settings(_env_file=None, public_site=True, support_email="support@othor.ai")  # type: ignore[call-arg]
    m = trial_started(to="a@b.example", company_name="Co", slug="co", ends_on="15 Dec 2026",
                      purge_on="14 Jan 2027", days=14, settings=st)  # fmt: skip
    assert offenders([("subject", m.subject), ("text", m.text)]) == []
