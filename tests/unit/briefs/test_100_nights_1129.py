# SPDX-License-Identifier: Apache-2.0
"""The 100-night test of 29 Nov 2026 (0.42.2), fixed in 0.42.3: good news titled the brief; an
action with no one to ask printed a stray " · "; two systems that differ were named by their keys
("erp_db (MySQL) · derived"); a bank account read "the HDFC current bank". Each fix is a new rule
or text version, so a run sealed before replays with its own words."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from othor.briefs import rules, title
from othor.engine import sweep_text


def _f(fp: str, change: str, good: bool = False) -> dict:
    return {"fingerprint": fp, "change": change, "slots": {"good_news": True} if good else {}}


def test_good_news_never_titles_the_brief_while_money_is_at_risk(monkeypatch) -> None:
    risk = {**_f("a", "Still open · day 4"), "days_open": 4}
    good = _f("g", "New", good=True)
    monkeypatch.setattr(title, "headline", lambda fs: fs[0]["fingerprint"])
    assert title.lead_headline([risk, good]) == "Still open, day 4: a"
    with rules.brief_rules("6"):  # a run sealed before replays as it was
        assert title.lead_headline([risk, good]) == "g"
    # nothing at risk: the good news may title it
    assert title.lead_headline([good]) == "g"
    # a changed risk item still leads
    assert title.lead_headline([_f("w", "Worse"), good]) == "w"


def test_an_action_with_no_one_to_ask_has_no_stray_dot() -> None:
    root = Path(__file__).resolve().parents[3] / "othor" / "web" / "pdf"
    src = (root / "brief.html").read_text()
    line = next(x for x in src.splitlines() if "{% for a in actions %}" in x)
    env = Environment(loader=FileSystemLoader(str(root)), autoescape=True)
    tpl = env.from_string("{% set actions = acts %}{% if actions %}" + line)
    no_one = tpl.render(acts=[{"said": "x", "status": "Off track", "who": None, "by": "By 31 Mar"}])
    assert " · By 31 Mar" not in no_one and "By 31 Mar" in no_one
    asked = tpl.render(
        acts=[{"said": "x", "status": "", "who": {"name": "Leela", "role": ""}, "by": "By 31 Mar"}]
    )
    assert "Ask Leela" in asked and " · By 31 Mar" in asked


def test_two_systems_are_named_in_plain_words() -> None:
    f = {
        "detector": "cross_source",
        "metric": "net_revenue",
        "money": "581000",
        "slots": {
            "a": "erp_db (MySQL) · derived",
            "b": "Google Sheets · MIS-Weekly",
            "period": "2026-10-19",
            "grain": "week",
        },
    }
    spec = {"metrics": {"net_revenue": {"name": "Net revenue"}}}
    t = sweep_text.words(f, spec)
    assert t["title"].startswith("Your MySQL database and the MIS-Weekly sheet differ by")
    assert "erp_db" not in t["title"] and t["version"] == sweep_text.PLAIN_VERSION
    with sweep_text.source_names({"erp_db": "Indigo ERP"}):
        assert sweep_text.words(f, spec)["title"].startswith("Indigo ERP and the MIS-Weekly")
    with sweep_text.plain_sides(False):  # replay of a run sealed before
        assert sweep_text.words(f, spec)["title"].startswith("erp_db (MySQL) · derived and")


def test_a_bank_account_is_an_account() -> None:
    spec = {"breakdowns": {"bank": {"name": "bank"}, "plant": {"name": "plant"}}}
    hdfc = {"breakdown": "bank", "breakdown_value": "HDFC current"}
    assert sweep_text.part(hdfc, spec) == " in the HDFC current account"
    assert sweep_text.part({"breakdown": "plant", "breakdown_value": "Surat"}, spec) == (
        " in the Surat plant"
    )
    with sweep_text.plain_sides(False):
        assert sweep_text.part(hdfc, spec) == " in the HDFC current bank"
