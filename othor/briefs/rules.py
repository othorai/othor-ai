# SPDX-License-Identifier: Apache-2.0
"""The rules a brief issue is made by, sealed in the run's context (`brief_rules`) so a replay
makes the same issue byte for byte (rule 2), as `figure_style` (#157) and `detector_versions`
(#138) are. A context sealed before names none and replays with rules 1.

- **1:** the rules up to 0.39.1.
- **2** (0.39.2, the 100-night test of 26 Nov 2026): yesterday's place never beats a finding with
  more at stake or a new one (#162); every item asks by Ask today's owner rule, whatever its
  place (#163); the Situation never says the title again, after "Still open, day N:" or in the
  titling item's own words (#164); a still-open row's better or worse and the suggestion's
  "unchanged for" read from one baseline, the item's last change (#165).
- **3** (0.40, good direction): a headline tile outside its band is red only when it moved the
  bad way for the number's good direction (its goal's, or its own setting); the good way is
  green, a number to just watch and a range it stayed inside are neither (#166 item 10). Good
  news ranks after every item with money at risk (never keeps or takes a place above one, so
  it never titles the brief or asks today while one exists), gets no Action plan step and is
  not an open problem (not in "N still open", the longest open or "Set it aside for a
  week?"); a known pause the lead already names isn't said again before it (the 100-night
  run on 0.40).
- **4** (0.41, Sweep charts): a forecast breach item carries its own chart (the weeks up to the
  one outside its range, with the range expected before each; the email draws it as a 520 × 150
  picture, owner 26 Nov 2026), and an Outside item its 300 × 56 sparkline (the company number
  with the outside number moved on by its lead behind it). An issue made by rules 3 has neither.
- **5** (0.42, a demo check of 27 Nov 2026): Home's weather (and its outlook) reads a goal's
  forecast where the brief does, the one source (`goals_shown`, 21 Nov), not the forecast of
  record, and writes a goal's figures as the brief's goal row does: the target's decimals and
  its unit ('₹3.11 against the ₹3.10 goal', never '3.1 against the 3.1 goal', #170).
- **6** (fixes 0.42.1, a partner's brief of 27 Nov 2026): an item on one part of a number names the
  part in its consequence ("Premium collected · Himalayan", not the goal's name alone); the
  Situation never says the same sentence twice; and "Since yesterday" counts good news apart
  (`good news`), never as new, worse, better or open, as 0.40 keeps it out of "still open".
- **7** (0.42.3, the 100-night test of 29 Nov 2026): good news never titles the brief while an
  item with money at risk is in it, even when only the good news changed ("Still open, day N:"
  the top item then); a goal heading for its target with its range crossing it is marked
  `wide` ("On course, wide range", #197).
- **8** (0.42.4, the 100-night test and a tester's findings of 30 Nov 2026): the "Open items,
  night by night" chart counts as "N still open" does (no good news, #210); a forecast's reason
  has no colon inside ("Too uncertain to call right now, as its range is too wide"); the part
  that moved most is named beside a goal's chance only when it explains it; a brief whose areas
  were saved as an empty list keeps the whole company, as one with none (#207: its watches,
  goals and items were all left out).
- **9** (0.43.3, indigodemo's Leadership brief of 1 Dec 2026): a forecast breach item with fewer
  than three periods that had a forecast of record (its line can't be drawn) carries a range bar
  instead: the range expected before the period, the expected value and where it came in. An
  issue made by rules 8 keeps no chart for it.
- **10** (0.47.1, the ABG demo run #0329): a headline number that stayed put is said by what it
  did ("within its usual range", "unchanged", "on track for its goal"), never "on plan", which
  read as a goal beside goal rows saying Off track or At risk. An issue made by rules 9 says
  "on plan".
- **11** (0.47.2, the ABG demo run #0329, numbers that agree): a What's ahead row whose chosen
  method only repeats the last value says there is no trusted forecast yet, never the last actual
  as a forecast; a goal row the forecast can't call (its projection from the forecast of record)
  says "at today's pace", never "tracking"; the outlook reads the forecast the brief and the
  Forecasts page read (the selected one, not the forecast of record), and its weeks are the
  calendar weeks (Mon–Sun) of the weekly forecasts, the first the week the run date falls in,
  as the brief's "this week" is. An issue made by rules 10 keeps the rolling 7-day weeks.
- **12** (0.50.1, #322): a finding the owner added to a daily brief (Add to a brief, its pattern
  in the version's `pinned`) stays one of its items however long it is unchanged; it never moves
  to "Still open" after a week. Rules 1–11 compared its fingerprint with the pinned patterns, so
  it settled like any other (and the pinned place couldn't find it); their issues keep that.

- **14** (0.53, #332, the sample-companies quality check of 7 Dec 2026): yesterday's items keep
  their places among themselves only within the 10% tie; one that ranks before another kept item
  tonight with clearly more at stake takes its place back. The lead rule (rules 13) stores the
  lead as item 1, so an item that led one night as Worse kept first place over a bigger item
  also kept. An issue made by rules 13 keeps that order.

- **15** (0.53.1, #339, the 100-night run of 7 Dec 2026): a finding folded into another is not
  listed under "Since last week · Fixed" nor counted as fixed, nor marked by the Open items
  chart's "N fixed" dots: it is still open, under the finding it was folded into. Rules 1–14
  listed it there ("Folded into another finding on …"); their issues keep that. And (#337) a
  finding folded into another some nights ago, whose own check then went quiet, that stands on
  its own again came back (`night_facts`, from the stored nights): rules 13–14 knew only the
  night before and tagged it New.

- **16** (Sunny Oak's Leadership brief of 14 Dec 2026, owner): a step change the bad
  way with no goal, still holding, is due at the close of the month now running ("December
  close in 18 days"), so it ranks by the month like the other findings that cost money each
  month; before, it had no date and ranked as beyond 90 days, so a measured $1.2M step came
  4th behind two Likely items. And two findings that tell one story on two numbers (the same
  detector, breakdown, parts and window: a part's fall hidden by another's rise on order value
  and on net revenue) take one place: the higher-scoring is the item, the other rides with it
  (`also`: its number, title and money, opening its own finding). Rules 1–15 ranked both;
  their issues keep that.
- **17** (Sunny Oak's 100 nights, 13 Dec 2026): a quiet day's headline counts what is still
  open by the rule the "Still open" list counts it (`figures.is_open_problem`: good news isn't
  still open), so "3 items are still open" no longer sits over a list of 2 (#398). And a finding
  takes the age of one folded into it only when it began the night that one was folded in (#296);
  folded into a finding already open on its own, it keeps its own age, so an item New on 1 Dec
  reads "day 2" on 2 Dec, not "day 7" (#388). Rules 1–16 keep their counts and ages.
- **18** (External Signals, owner 18 Dec 2026; #430, #432): an Outside item names both
  numbers in its headline ("Brent crude oil price rose 45.8% in March · Fuel surcharge per case
  usually follows in about 3 months") and carries the pair chart (the company's number up to now,
  the outside number moved on by its lead past now, each line named, now marked and the period to
  watch shaded), drawn from the series and window its words come from; it keeps its link's key so
  an admin can stop tracking it from the brief. Rules 4–17 keep the sparkline and the old words.
  Also in 18 (0.61.0, owner 18 Dec 2026): "Also worth a look" after the ranked items, at most three
  cards, never the lead: a two-systems finding waiting to be confirmed (Check this, with Confirm)
  and what Sweep › Also found lists (a lead, a pile-up under a limit, an average over two
  groups; "No money linked"), from the night's stored results and probes (`also.items`). A
  two-systems card draws chart A (#434): its records by days waiting, the ones not yet due grey
  before the dashed limit. An issue made by rules 1–17 has no such part.
- **19** (Sunny Oak's Leadership brief of 2 Nov, owner 20 Dec 2026, option B): the line under the
  headline says what moved first, then what held: the headline numbers outside their usual range
  (never one a known pattern explains, nor a stale one), the bad way before the good, the largest
  first, the first in its tile's words and the second short ("Freight per case is 34% above its
  usual range and gross margin 1.9 points below"; the tile keeps its short words, `short`), the
  rest counted ("2 more moved"), then at most two that held ("cases shipped holds"; more: "the
  rest hold"); it never names the headline's own number. With nothing outside its range it says
  what stayed put, as rules 10. Rules 10–18 named only the numbers that stayed put, the
  headline's own among them ("On-time shipping is within its usual range." under "On-time
  shipping stepped down"), never the four that moved; their issues keep that.
  Also in 19 (0.61.1, #455): an "Also worth a look" card with no money says how long it has been
  there ("New", then "Open · day N", from the last issue's cards, `previous_also`), and a
  two-systems card's grey line says what the gap is, never the title again. Rules 18 issues keep
  their cards as made.
- **20** (public issue #327, a reader on a phone, 25 Dec 2026): a What's ahead row with no
  forecast says, in plain words from code, what its reason means and what happens next
  (`why_more`), behind an (i) of its own on the page and the read-only link; the email and the
  PDF show the reason alone, so they stay short (owner, 29 Dec 2026). Only the reason really
  behind the row says more: a goal's own (`period_over`, `no_band`) still reads as too little
  history, alone, and so do a number the forecast step never had on its list (as in a
  new brief's first issue, made from the last run's files) and a listed one with a method tested
  on the series its forecast comes in, or with the periods a method is always tested from (10
  weeks, or 16 months), which may have no forecast for another cause.
  A number whose source wasn't read tonight says so, naming only the sources it waits for, each
  in a sentence as a two-systems card's stored words name it and never by its key ("Waiting for
  the ERP to update", `also.run_names`): every point of such a number is stale and the forecast
  step reads none, so it read as too little history. A definition change says the number's own
  periods ("in a few months" for a monthly number). Rules 1–19 keep their words.

How a figure is written (its unit, a share's change in points, the one goal wording "at today’s
pace … against the … goal") is not a brief rule: it is the figure style (`values.FIGURE_STYLE`,
10 from 0.48: 9 the one formatter, 10 its figures kept as tokens), which the brief step seals
beside these rules (`step.from_files`), so a brief and the findings it repeats are written in one
style.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

BRIEF_RULES = "20"
_RULES: ContextVar[str] = ContextVar("brief_rules", default=BRIEF_RULES)


@contextmanager
def brief_rules(rules: str | None) -> Iterator[None]:
    """Issues made by a sealed run's rules (replay); None: tonight's."""
    token = _RULES.set(str(rules or BRIEF_RULES))
    try:
        yield
    finally:
        _RULES.reset(token)


def at_least(n: int) -> bool:
    r = _RULES.get()
    return r.isdigit() and int(r) >= n


def sealed_in(context: Any, key: str) -> str | None:
    """A rule a run sealed in its context (`brief_rules`, `figure_style`); a context sealed
    before names none: "1". No stored context (none was written): tonight's (None)."""
    if not isinstance(context, dict):
        return None
    return str(context.get(key) or "1")
