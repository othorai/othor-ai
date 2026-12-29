# SPDX-License-Identifier: Apache-2.0
"""Money and times go through the one formatter (othor/core/fmt.py, M12b), so the v0.15 currency
setting and the viewer's and recipient's time zone change one module, not templates.

- No Python code outside fmt.py builds a "₹<number>" string (an f-string `₹{…}`).
- No template writes "₹{{ … }}" or formats a time with strftime or time_hm; times use
  fmt.clock().
Parsers that read "(₹ L)" from a sheet header are input, not display, and aren't matched."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "othor"
PY_MONEY = re.compile(r"f\"[^\"\n]*₹\{|f'[^'\n]*₹\{")
TPL_MONEY = re.compile(r"₹\{\{")
TPL_TIME = re.compile(r"strftime\([^)]*%H|fmt\.time_hm\(")


def test_no_hand_made_rupee_strings_in_code() -> None:
    bad = []
    for f in ROOT.rglob("*.py"):
        if f.name == "fmt.py":
            continue
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if PY_MONEY.search(line):
                bad.append(f"{f.relative_to(ROOT)}:{n}: {line.strip()}")
    assert bad == [], "₹ outside fmt:\n" + "\n".join(bad)


def test_templates_use_the_formatters() -> None:
    bad = []
    for f in (ROOT / "web" / "templates").rglob("*.html"):
        if "components_demo" in f.parts:
            continue
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if TPL_MONEY.search(line) or TPL_TIME.search(line):
                bad.append(f"{f.relative_to(ROOT)}:{n}")
    for f in (ROOT / "mail" / "templates").rglob("*"):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if TPL_MONEY.search(line):
                bad.append(f"{f.relative_to(ROOT)}:{n}")
    assert bad == [], "format money and times with fmt:\n" + "\n".join(bad)


SCALING = re.compile(r"/\s*1e[57]\b|10\s*\*\*\s*[57]\b|\b10_000_000\b|\"10000000\"|\"100000\"")
# input parsers read "(₹ lakh)" from a sheet header, and the number guard reads "2 crore" in a
# model's sentence to check it (PR #83): input, not display
INPUT_PARSERS = {"connectors/sheets/detect.py", "core/numerals.py"}


def test_no_hand_made_lakh_or_crore_scaling() -> None:
    """M15.6: money is scaled by the company's style (fmt, finding_charts.money_unit), never by a
    fixed lakh or crore, so a USD company never sees crore-scaled numbers."""
    bad = []
    for f in ROOT.rglob("*.py"):
        rel = str(f.relative_to(ROOT))
        if f.name == "fmt.py" or rel in INPUT_PARSERS:
            continue
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if SCALING.search(line):
                bad.append(f"{rel}:{n}: {line.strip()}")
    assert bad == [], "scale money with fmt:\n" + "\n".join(bad)


# --- 0.48 "One figure, one place" (owner, 4 Dec 2026) --------------------------------------------
# A metric's figure on a page, in a chat card or a view is written by the one unit-aware formatter
# (`othor/briefs/values.py`: `figure`, `text`, `change`, `goal_words` …), never by a page applying
# fmt.pct / fmt.num / fmt.money / fmt.inr to it itself: a fix on one page then reaches every page.
# A call is suspect when it is a money call, or a pct / num call on an argument named like a
# metric's value (value, projection, target, change, before, after …). Genuine shares, counts,
# probabilities and settings stay, each in ALLOWED with its reason.

REPO = ROOT.parent
# 0.52: pages make typed values (`N.money(x)` …) where they called fmt's functions; the same rule
# holds for the kind a page picks itself: a metric's figure takes its kind from its number
# (`values.figure`, `N.of`, `N.of_metric`), never a page's guess
CALL = re.compile(r"N\.(percent|count|number|money|multiple|days|hours)\(")
VALUE_NAMES = re.compile(
    r"\b(value|values|projection|target|actual|change|before|after|amount|point|p10|p50|p90|"
    r"lower|upper|threshold|mean|money|level|now|was|kept|last|prev|diff|delta|gap|short_by|"
    r"to_date|expected)\b"
)
MONEY_CALLS = {"money", "multiple"}

# (file, a piece of the call's argument text) → why it isn't a metric's figure written by hand
ALLOWED: dict[tuple[str, str], str] = {
    ("othor/web/sweep_report.py", 'x["amount"]'): (
        "a test's money at stake as the gate weighed it (the Detailed Sweep report, 0.61.0), "
        "one unit per table; a finding keeps its own stored money words"
    ),
    ("othor/web/ontology_view.py", "amount"): "the materiality floor: a money setting",
    ("othor/web/ontology_view.py", "suggest"): "the floor suggested: 1% of a month's revenue",
    ("othor/web/routes/ontology.py", "amount"): "the materiality floor: a money setting",
    ("othor/web/sources_view.py", "totals_by"): "a sheet column read as lakh or crore: input",
    ("othor/web/templates/components/sources.html", "mc.values()"): "a count of matched rows",
    ("othor/web/templates/components/sources.html", "match_counts"): "a count of matched rows",
    ("othor/web/templates/sources/_panel_tables.html", "counts.values()"): "a count of rows",
    ("othor_ee/data_spy/view.py", "abs(v)"): "the parts with no real change, in the step's unit",
    ("othor_ee/data_spy/view.py", 'st["volume"]'): "a money change split by volume (money)",
    ("othor_ee/data_spy/view.py", "st['price']"): "a money change split by price (money)",
    ("othor_ee/data_spy/view.py", 'st["mix"]'): "a money change split by mix (money)",
    ("othor_ee/data_spy/view.py", 'st["rest"]'): "the rest of a money change (money)",
    ("othor_ee/data_spy/view.py", "st['change']"): "a money change split by price and volume",
    ("othor_ee/data_spy/view.py", "st['p']"): "a price per unit: rupees by construction",
    ("othor_ee/data_spy/view.py", "i['before']"): "a count of days with data",
    ("othor_ee/data_spy/view.py", 'i["before"]'): "a count of days with data",
    ("othor_ee/data_spy/view.py", "i['money']"): "a cross-check's unmatched records' value: money",
}


def _guarded() -> list[Path]:
    files = [
        *ROOT.glob("web/**/*.py"),
        *ROOT.glob("web/**/*.html"),
        *ROOT.glob("tools/**/*.py"),
        *(REPO / "othor_ee").glob("**/view*.py"),
        *(REPO / "othor_ee").glob("**/templates/**/*.html"),
    ]
    return sorted(
        # the component gallery shows made-up figures; tests are not pages
        f
        for f in set(files)
        if "components_demo" not in str(f) and "tests" not in f.parts
    )


def _arg(line: str, open_at: int) -> str:
    depth = 0
    for i in range(open_at, len(line)):
        depth += {"(": 1, ")": -1}.get(line[i], 0)
        if depth == 0:
            return line[open_at + 1 : i]
    return line[open_at + 1 :]


def test_pages_write_a_metric_figure_through_the_one_formatter() -> None:
    bad, used = [], set()
    for f in _guarded():
        rel = str(f.relative_to(REPO))
        for n, line in enumerate(f.read_text().splitlines(), 1):
            for m in CALL.finditer(line):
                arg = _arg(line, m.end() - 1)
                if m.group(1) not in MONEY_CALLS and not VALUE_NAMES.search(arg):
                    continue  # a count, a share of a whole, a chance: fmt's own
                ok = next((k for k in ALLOWED if k[0] == rel and k[1] in arg), None)
                if ok is None:
                    bad.append(f"{rel}:{n}: N.{m.group(1)}({arg})")
                else:
                    used.add(ok)
    assert bad == [], (
        "write a metric's figure with othor.briefs.values.figure (or allow it with a reason):\n"
        + "\n".join(bad)
    )
    # the core edition has no othor_ee: its exceptions are not there to use
    present = {k for k in ALLOWED if (REPO / k[0]).exists()}
    assert present == used, f"allowed but no longer used: {present - used}"


def test_the_guard_catches_a_hand_written_figure(tmp_path: Path) -> None:
    line = "text = f\"{N.percent(r['value'])} · {N.show(N.money(g['projection']))}\""
    hits = [m.group(1) for m in CALL.finditer(line)]
    assert hits == ["percent", "money"]
    assert VALUE_NAMES.search(_arg(line, line.index("N.percent(") + len("N.percent")))
    assert not VALUE_NAMES.search("len(rows)")


# --- 0.52 "Typed numbers" (owner, 6 Dec 2026) -----------------------------------------------------
# A figure is printed one way: as a typed value by `N.show` / `N.group` (othor/core/numbers.py).
# No module calls one of fmt's number functions itself, so a figure can't pick its own function,
# decimals or scale; the formatter modules are the only exceptions.

NUMBER_FN = re.compile(
    r"(?<![\w.])fmt\.(pct|num|money|money_in|money_like|inr|inr_plain|inr_plain_band|"
    r"inr_cr_band|inr_cr_rounded|times|days|hours|ms|seconds|count_short)\("
)
FORMATTER = {"othor/core/fmt.py", "othor/core/numbers.py", "othor/briefs/values.py"}


def _app_files() -> list[Path]:
    out = []
    for base in (ROOT, REPO / "othor_ee"):
        for f in base.rglob("*"):
            if f.suffix not in (".py", ".html", ".txt") or "tests" in f.parts:
                continue
            if str(f.relative_to(REPO)) not in FORMATTER:
                out.append(f)
    return sorted(out)


def test_no_number_is_printed_outside_the_formatter() -> None:
    bad = []
    for f in _app_files():
        for n, line in enumerate(f.read_text().splitlines(), 1):
            m = NUMBER_FN.search(line)
            if m:
                bad.append(f"{f.relative_to(REPO)}:{n}: fmt.{m.group(1)}(")
    assert bad == [], (
        "print a figure as a typed value (`N.show(N.money(x))`, `{{ N.count(n) | show }}`):\n"
        + "\n".join(bad)
    )
    assert NUMBER_FN.search("x = fmt.num(rows)") and not NUMBER_FN.search("fmt.clock(t)")


def test_show_refuses_a_bare_number() -> None:
    """A template's `show` filter (and `N.show`) takes typed values only: a bare float fails."""
    import pytest

    from othor.core.numbers import N
    from othor.web.templating import templates

    with pytest.raises(TypeError):
        templates.env.from_string("{{ x | show }}").render(x=1.5)
    assert templates.env.from_string("{{ N.percent(x) | show }}").render(x=0.5) == "50%"
    with pytest.raises(TypeError):
        N.show(Decimal("1.5"))  # type: ignore[arg-type]


# a lakh or a crore (a million) as a hand-made Decimal: money scaled by a fixed unit, never the
# company's (a USD company saw crore), or a threshold that only reads right in rupees
DECIMAL_SCALING = re.compile(
    r"Decimal\(\s*[\"']1e[5-7][\"']\s*\)|Decimal\(\s*[\"']10{5,7}[\"']\s*\)"
    r"|Decimal\(\s*10_?0{2}_?0{3}(_?0{2,3})?\s*\)"
)
SCALING_OK = {
    "othor/core/fmt.py": "the one money formatter's own units",
    "othor/briefs/values.py": "`parse`: a typed '1.2 Cr' or '5 lakh' read back (input)",
    "othor/ontology/size.py": "a business's size band is defined in ₹ crore (converted by rate)",
}


def test_no_fixed_lakh_or_crore_decimal() -> None:
    """0.48: `Decimal("1e7")` / `Decimal("1000000")` scaling (What's ahead, the action plan,
    Sweep's money column) wrote a USD company's figures against a crore; use fmt's units."""
    bad = []
    for base in (ROOT, REPO / "othor_ee"):
        for f in base.rglob("*.py"):
            rel = str(f.relative_to(REPO))
            if "tests" in f.parts or rel in SCALING_OK:
                continue
            for n, line in enumerate(f.read_text().splitlines(), 1):
                if DECIMAL_SCALING.search(line):
                    bad.append(f"{rel}:{n}: {line.strip()}")
    assert bad == [], "scale money with fmt (fmt.CRORE, values.big_money()):\n" + "\n".join(bad)
    assert DECIMAL_SCALING.search('if abs(d) < Decimal("1e7"):')
    assert DECIMAL_SCALING.search('step = Decimal("1000000")')
