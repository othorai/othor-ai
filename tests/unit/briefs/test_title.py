# SPDX-License-Identifier: Apache-2.0
"""The brief's words (docs/04 §9, 4h1): templates from computed values, each clause only when the
data makes it true; the title and Ask today checks run as code before the brief is made."""

from __future__ import annotations

from othor.briefs import rules, title


def _p1(drill=None):
    slots = {
        "fall": {"name": "South", "change": "-14000001.60"},
        "rise": {"name": "West", "change": "12100000.00"},
        "net": "-1900000.00",
        "period": "2026-10-01",
        "previous": "2026-09-01",
    }
    if drill:
        slots["drill"] = drill
    return {
        "fingerprint": "p1",
        "detector": "net_hiding_gross",
        "metric": "net_revenue",
        "state": "assessed",
        "confidence": "high",
        "money": "14000001.60",
        "slots": slots,
        "text": {
            "title": "South fell ₹1.4 Cr; West’s rise hid it",
            "line": "Net revenue moved −₹0.19 Cr from September to October.",
            "question": {
                "text": "What changed for South customers in October?",
                "to": [{"name": "Leela Tandon", "role": "Head of Finance"}],
            },
        },
    }


DRILL = {
    "value": "South",
    "accounts": [
        {"name": "Ravira Exports", "change": "-5400000", "last": "2026-10-09"},
        {"name": "Tessora EU", "change": "-3300000", "last": "2026-10-08"},
        {"name": "Skarfab", "change": "-1100000", "last": "2026-10-06"},
    ],
    "share": "0.70",
    "fall": "-14000001.60",
    "to": "2026-10-31",
}


def test_p1_title_has_its_clauses_only_when_true():
    t = title.headline([_p1(DRILL)])
    assert t == (
        "South fell ₹1.4 Cr while West’s growth hid it; three accounts carry 70% of the drop "
        "and none has invoiced since 9 Oct."
    )
    # one account invoiced after the 9th: the 'none has invoiced' clause is dropped
    late = {
        **DRILL,
        "accounts": [*DRILL["accounts"][:2], {**DRILL["accounts"][2], "last": "2026-10-20"}],
    }
    assert title.headline([_p1(late)]).endswith("three accounts carry 70% of the drop.")
    # under 70% explained: the title says what is measured, the rest is not determinable
    low = {**DRILL, "share": "0.55"}
    assert title.headline([_p1(low)]).endswith(
        "three accounts carry 55% of the drop; the rest is not determinable from current sources."
    )
    assert title.headline([_p1()]) == "South fell ₹1.4 Cr while West’s growth hid it."


def test_the_title_check_rejects_the_boards_bad_examples():
    items = [_p1(DRILL)]
    assert title.check_title("Leadership brief · week 44", items) == ["label"]
    assert title.check_title("Revenue is under the forecast band", items) == ["label"]
    assert title.check_title("Revenue is 8% under band", items) == ["no position"]
    assert title.check_title(title.headline(items), items) == []


def test_the_ask_today_check():
    ok = {
        "text": "Have Ravira Exports, Tessora EU and Skarfab moved orders elsewhere?",
        "to": "Priya Menon",
    }
    assert title.check_ask(ok) == []
    assert title.check_ask({"text": "How are we tracking on South?", "to": None}) == ["no owner"]
    assert title.check_ask(
        {"text": "Review receivables, order book and pricing", "to": "Leela Tandon"}
    ) == ["not a question"]
    assert title.check_ask({"text": "Why? And what next?", "to": "Leela Tandon"}) == [
        "more than one"
    ]


def test_ask_today_from_the_drill_goes_to_the_owner_of_customers():
    owners = [
        {"name": "Leela Tandon", "role": "Head of Finance", "areas": ["net_revenue"]},
        {"name": "Priya Menon", "role": "Head of Sales", "areas": ["customer", "order_book"]},
    ]
    got = title.ask_today([_p1(DRILL)], owners)
    assert got == {
        "text": (
            "Have Ravira Exports, Tessora EU and Skarfab moved orders elsewhere, "
            "or are they on hold?"
        ),
        "to": "Priya Menon",
        "role": "Head of Sales",
    }
    plain = title.ask_today([_p1()], owners)
    assert plain["text"] == "What changed for South customers in October?"
    assert plain["to"] == "Leela Tandon"
    assert title.ask_today([], owners) is None


def test_the_line_names_what_is_on_plan():
    tiles = [
        {
            "label": "Net revenue · Oct",
            "metric": "net_revenue",
            "comparison": {"kind": "band", "text": "1% under band"},
        },
        {
            "label": "Gross margin per metre · week of 19 Oct",
            "metric": "gross_margin_per_metre",
            "comparison": {"kind": "band", "text": "in band"},
        },
        {
            "label": "DSO · Oct",
            "metric": "dso",
            "comparison": {"kind": "goal", "text": "on track for 45 · vs target"},
        },
    ]
    names = {
        "gross_margin_per_metre": "Gross margin per metre",
        "dso": "DSO",
        "net_revenue": "Net revenue",
    }
    # brief rules 10 (0.47.1): said by what each did, never "on plan" (read as a goal)
    with rules.brief_rules("18"):
        assert title.line(tiles, names) == (
            "Gross margin per metre is within its usual range; DSO is on track for its goal."
        )
    # rules 19 (owner, 20 Dec 2026): what moved first, then what held
    assert title.line(tiles, names) == (
        "Net revenue is 1% under band; gross margin per metre and DSO hold."
    )
    assert title.quiet_title(tiles[1:], names) == (
        "Gross margin per metre is within its usual range; DSO is on track for its goal; "
        "nothing significant came up."
    )
    with rules.brief_rules("9"):  # an issue made by rules 9 replays as it was
        assert title.line(tiles, names) == "Gross margin per metre and DSO are on plan."
        assert title.quiet_title(tiles[1:], names) == (
            "Gross margin per metre and DSO are on plan; nothing significant came up."
        )


def test_headline_numbers_in_their_usual_range_are_said_so():
    """0.47.1 (ABG run #0329): "on-time delivery … all on plan" sat above goals saying Off track."""
    band = {"kind": "band", "text": "in band"}
    tiles = [
        {"label": "On-time delivery", "metric": "otd", "comparison": band},
        {"label": "Freight per litre", "metric": "freight", "comparison": band},
    ]
    names = {"otd": "On-time delivery", "freight": "Freight per litre"}
    assert title.line(tiles, names) == (
        "On-time delivery and freight per litre are within their usual range."
    )
    assert title.steady_lead(tiles) == "All 2 headline numbers are within their usual range. "
    assert "on plan" not in title.line(tiles, names)


def test_a_known_pause_is_named_next_to_the_split_and_left_out_of_ask_today():
    paused = {
        **DRILL,
        "accounts": [
            *DRILL["accounts"][:2],
            {
                **DRILL["accounts"][2],
                "paused": {"until": "2026-12-01", "answered_on": "2026-10-30"},
            },
        ],
    }
    t = title.headline([_p1(paused)])
    assert t == (
        "South fell ₹1.4 Cr while West’s growth hid it; three accounts carry 70% of the drop "
        "and none has invoiced since 9 Oct; one is Skarfab’s known pause to 1 Dec."
    )
    assert title.pause_sentence(paused) == (
        "Skarfab is on a known pause to 1 Dec (your answer, 30 Oct)."
    )
    owners = [{"name": "Priya Menon", "role": "Head of Sales", "areas": ["customer"]}]
    ask = title.ask_today([_p1(paused)], owners)
    assert ask["text"] == (
        "Have Ravira Exports and Tessora EU moved orders elsewhere, or are they on hold?"
    )
    assert "Skarfab" not in ask["text"]


def _aov(change):
    return {
        "fingerprint": "aov",
        "detector": "changepoint",
        "metric": "aov",
        "money": "588000",
        "change": change,
        "days_open": 2,
        "text": {"title": "Average order value stepped up in the week of 12 Oct"},
    }


def test_the_title_leads_with_what_changed_tonight():
    # owner, 16 Nov 2026: the same top finding titled every brief for five days. What changed
    # leads, as in the email subject (M15.7d); nothing changed says how long it has been open.
    top = {**_p1(), "change": "Open · day 5", "days_open": 5}
    assert title.lead_headline([top, _aov("Worse")]) == (
        "Average order value stepped up in the week of 12 Oct."
    )
    assert title.lead_headline([top, _aov("Came back")]).startswith("Average order value")
    assert title.lead_headline([top, _aov("Open · day 2")]) == (
        "Still open, day 5: South fell ₹1.4 Cr while West’s growth hid it."
    )
    # the first brief: everything is new, so the top item leads as before
    assert title.lead_headline([{**_p1(), "change": "New"}]) == title.headline([_p1()])
    # rules 13 (owner, 6 Dec 2026, #315): Better leads when it is the night's biggest change; by
    # rules 12 it was not news for the title (it went down the list)
    assert title.lead_headline([top, _aov("Better")]).startswith("Average order value")
    with rules.brief_rules("12"):
        assert title.lead_headline([top, _aov("Better")]).startswith("Still open, day 5")
    assert title.lead_headline([]) == ""


def _breach(first: str, period: str, grain: str = "week") -> dict:
    return {
        "fingerprint": "b1",
        "detector": "forecast_breach",
        "metric": "orders_value",
        "change": "Open · day 33",
        "days_open": 33,
        "first_seen": {"date": first},
        "money": "14700000",
        "slots": {"grain": grain, "period": period},
        "text": {"title": "Order value came in 134% above its forecast for the week of 21 Dec"},
    }


def test_a_lead_that_moved_on_to_a_newer_week_says_so():
    # #561: "Still open, day 33: … for the week of 21 Dec" read as if that week had been open 33
    # days. The finding is older than the week its words now name
    said = "Order value came in 134% above its forecast for the week of 21 Dec."
    moved = _breach("2026-11-30", "2026-12-21")
    assert title.lead_headline([moved]) == f"Still open, day 33. Latest: {said}"
    # still about the week (or month) it began with: as before
    for same in (_breach("2026-12-29", "2026-12-21"), _breach("2026-12-02", "2026-11-01", "month")):
        assert title.lead_headline([same]) == f"Still open, day 33: {said}"
    assert title.lead_headline([{**moved, "detector": "changepoint"}]).startswith(
        "Still open, day 33: "
    )
    # both prefixes come off for the Situation (#164)
    assert title.STILL_OPEN.sub("", title.lead_headline([moved])) == said
    with rules.brief_rules("20"):
        assert title.lead_headline([moved]) == f"Still open, day 33: {said}"


# --- the line says what moved first, then what held (brief rules 19, owner 20 Dec 2026) -------


def _band_tile(metric, label, gap, side, last, lo, hi, *, role="negative", **extra):
    """A headline tile against its usual range, its words by the tile's own function
    (`tiles.range_words`) and its sparkline's last point and band as the tile draws them: the
    line ranks a move by them. `side` None: inside its range."""
    from othor.briefs.tiles import range_words
    from othor.charts.spec import Band, ChartSpec, Period, Series, Unit
    from othor.engine.finding_charts import dump

    when = "2026-10-26"
    chart = ChartSpec(
        id=f"tile:{metric}:week:{when}",
        kind="sparkline",
        title=f"{label} · weekly",
        unit=Unit("count"),
        period=Period("week", when, when),
        series=(Series(metric, label, "neutral", ((when, last),)),),
        band=Band(metric, 0.8, ((when, lo),), ((when, hi),)),
        alt_text=f"{label}.",
        provenance={"metric_id": metric},
    )
    if side is None:
        comp = {"kind": "band", "text": "within its usual range"}
    else:
        comp = {
            "kind": "band",
            "text": range_words(gap, side) + extra.pop("known", ""),
            "short": range_words(gap, side, short=True),
        }
    return {
        "metric": metric,
        "label": label,
        "comparison": comp,
        "role": role,
        "chart": dump(chart),
        **extra,
    }


SUNNY_NAMES = {
    "net_revenue": "Net revenue",
    "dso": "DSO",
    "gross_margin": "Gross margin",
    "cases_shipped": "Cases shipped",
    "freight_per_case": "Freight per case",
    "on_time": "On-time shipping",
}


def _sunny_2_nov():
    """Sunny Oak's Leadership brief of 2 Nov: four of six tiles outside their usual range (net
    revenue the good way); the headline is about on-time shipping, which stayed inside."""
    return [
        _band_tile("net_revenue", "Net revenue", "5%", "above", 105, 90, 100, role="positive"),
        _band_tile("dso", "DSO", "6%", "above", 53, 40, 50),
        _band_tile("gross_margin", "Gross margin", "1.9 points", "below", 28.1, 30, 34),
        _band_tile("cases_shipped", "Cases shipped", "", None, 10, 9, 11, role="neutral"),
        _band_tile("freight_per_case", "Freight per case", "34%", "above", 1.34, 0.8, 1),
        _band_tile("on_time", "On-time shipping", "", None, 95, 93, 97, role="neutral"),
    ]


def test_the_line_says_what_moved_first_and_never_the_headlines_own_number():
    tiles = _sunny_2_nov()
    got = title.line(tiles, SUNNY_NAMES, lead="on_time")
    # the second mover in its short form, made by the tile's own words function
    assert got == (
        "Freight per case is 34% above its usual range and gross margin 1.9 points below; "
        "2 more moved; cases shipped holds."
    )
    assert "on-time shipping" not in got.lower()
    # rules 18 (0.61.0) and before: only what stayed put, the headline's own number among them
    with rules.brief_rules("18"):
        assert title.line(tiles, SUNNY_NAMES, lead="on_time") == (
            "Cases shipped and on-time shipping are within their usual range."
        )


def test_bad_moves_before_good_then_by_size():
    tiles = _sunny_2_nov()
    # net revenue (the good way) comes after every bad move however large
    big_good = _band_tile(
        "net_revenue", "Net revenue", "50%", "above", 150, 90, 100, role="positive"
    )
    assert title.line([big_good, tiles[1]], SUNNY_NAMES, lead="on_time") == (
        "DSO is 6% above its usual range and net revenue 50% above."
    )
    # one more moved; on-time shipping held
    assert title.line(tiles, SUNNY_NAMES, lead="dso") == (
        "Freight per case is 34% above its usual range and gross margin 1.9 points below; "
        "1 more moved; cases shipped and on-time shipping hold."
    )
    # equal moves keep the tiles' order
    a = _band_tile("dso", "DSO", "10%", "above", 55, 40, 50)
    b = _band_tile("net_revenue", "Net revenue", "10%", "above", 110, 90, 100)
    assert title.line([a, b], SUNNY_NAMES, lead="on_time") == (
        "DSO is 10% above its usual range and net revenue 10% above."
    )


def test_a_night_with_only_good_moves_names_them():
    a = _band_tile("net_revenue", "Net revenue", "5%", "above", 105, 90, 100, role="positive")
    b = _band_tile("gross_margin", "Gross margin", "12%", "above", 38, 30, 34, role="positive")
    held = _band_tile("dso", "DSO", "", None, 45, 40, 50, role="neutral")
    assert title.line([a, b, held], SUNNY_NAMES, lead="on_time") == (
        "Gross margin is 12% above its usual range and net revenue 5% above; DSO holds."
    )


def test_a_tile_without_short_words_says_them_in_full():
    """A tile made without the short form (a stored issue shown today) keeps its full words."""
    a = _band_tile("dso", "DSO", "10%", "above", 60, 40, 50)
    b = _band_tile("net_revenue", "Net revenue", "1%", "below", 89, 90, 100)
    del b["comparison"]["short"]
    assert title.line([a, b], SUNNY_NAMES, lead="on_time") == (
        "DSO is 10% above its usual range and net revenue is 1% below its usual range."
    )


def test_what_held_briefly():
    steady = {"kind": "band", "text": "within its usual range"}
    held = [
        {"metric": m, "label": SUNNY_NAMES[m], "comparison": steady}
        for m in ("net_revenue", "dso", "gross_margin")
    ]
    mover = _band_tile("freight_per_case", "Freight per case", "34%", "above", 1.34, 0.8, 1)
    # more than two held, nothing else: the rest hold
    assert title.line([mover, *held], SUNNY_NAMES, lead="on_time") == (
        "Freight per case is 34% above its usual range; the rest hold."
    )
    # more than two held beside a number that neither moved nor held: counted, not "the rest"
    period = {
        "metric": "on_time",
        "label": "On-time",
        "comparison": {"kind": "period", "text": "+4% vs Sep"},
    }
    assert title.line([mover, *held, period], SUNNY_NAMES, lead="x") == (
        "Freight per case is 34% above its usual range; 3 others hold."
    )
    # a goal on track holds too
    goal = {
        "metric": "dso",
        "label": "DSO",
        "comparison": {"kind": "goal", "text": "on track for 45 days · vs target"},
    }
    assert title.line([mover, goal], SUNNY_NAMES, lead="x") == (
        "Freight per case is 34% above its usual range; DSO holds."
    )


def test_nothing_moved_says_what_held_without_the_headlines_number():
    steady = {"kind": "band", "text": "within its usual range"}
    tiles = [
        {"metric": m, "label": SUNNY_NAMES[m], "comparison": steady}
        for m in ("on_time", "net_revenue", "dso")
    ]
    assert title.line(tiles, SUNNY_NAMES, lead="on_time") == (
        "Net revenue and DSO are within their usual range."
    )
    assert title.line(tiles[:1], SUNNY_NAMES, lead="on_time") == ""
    # no lead named: as rules 17 said it
    assert title.line(tiles, SUNNY_NAMES) == (
        "On-time shipping, net revenue and DSO are within their usual range."
    )


def test_a_tile_a_known_pattern_explains_or_a_stale_one_is_not_a_mover():
    known = _band_tile(
        "dso", "DSO", "6%", "above", 53, 40, 50, role="muted", known=" · Diwali week"
    )
    stale = _band_tile("net_revenue", "Net revenue", "5%", "above", 105, 90, 100, stale="as of Fri")
    mover = _band_tile("freight_per_case", "Freight per case", "34%", "above", 1.34, 0.8, 1)
    assert title.line([known, stale, mover], SUNNY_NAMES, lead="on_time") == (
        "Freight per case is 34% above its usual range."
    )
