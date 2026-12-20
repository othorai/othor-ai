# SPDX-License-Identifier: Apache-2.0
"""Download the self-hosted web assets (fonts, htmx, the Lucide icon sprite) once and pin them
by SHA-256.

No page or email loads anything from a CDN (on-premise rule). Run this only to change a
version; the files and MANIFEST.json are committed.

    uv run python scripts/vendor_assets.py                 # everything
    uv run python scripts/vendor_assets.py --only icons    # one part (fonts, icons, htmx, alpine)

Each part merges into MANIFEST.json; parts not run are left as they are.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

STATIC = Path(__file__).resolve().parents[1] / "othor" / "web" / "static"
HTMX = "https://unpkg.com/htmx.org@2.0.4/dist/htmx.min.js"
# The CSP build: no eval/new Function, so `script-src 'self'` holds (M12). MIT licence.
ALPINE = "https://unpkg.com/@alpinejs/csp@3.14.9/dist/cdn.min.js"
FAMILIES = "family=Inter:wght@400;500;600;700&family=Geist+Mono:wght@400;500"
# The public website's extra faces (owner's design, 10 Nov 2026): kept apart from the app's, so
# fetching them never renames or re-pins the fonts the app and the chart PNGs use.
# Inter Light (the app serves 400-700, the same shapes the design was drawn in) and JetBrains Mono.
SITE_FAMILIES = "family=Inter:wght@300&family=JetBrains+Mono:wght@400;500"
LUCIDE = "https://unpkg.com/lucide-static@0.469.0/icons/{}.svg"  # ISC licence
# our icon name → Lucide icon. Templates call icon("name"); add a line here, then --only icons.
ICONS = {
    "home": "house",
    "dna": "dna",  # the website's hero pill (owner, 10 Nov 2026)
    "brief": "newspaper",
    "sweep": "activity",
    "standard": "stamp",  # the home page's reporting-standard banner (owner, 20 Dec 2026)
    "bot": "bot",  # the home hero's "Fully automated" line (owner, 19 Dec 2026)
    "ontology": "book-open-text",
    "sources": "database",
    "settings": "settings",
    "search": "search",
    "upload": "upload",
    "download": "download",
    "close": "x",
    "chevron-down": "chevron-down",
    "chevron-right": "chevron-right",
    "chevron-left": "chevron-left",
    "check": "check",
    "plus": "plus",
    "arrow-right": "arrow-right",
    "arrow-left": "arrow-left",
    "warning": "triangle-alert",
    "info": "info",
    "help": "circle-help",
    "copy": "copy",
    "external": "external-link",
    "more": "ellipsis",
    "refresh": "refresh-cw",
    "delete": "trash-2",
    "edit": "pencil",
    "filter": "list-filter",
    "calendar": "calendar",
    "mail": "mail",
    "lock": "lock",
    "sign-out": "log-out",
    "user": "user",
    "usage": "gauge",  # AI usage in the side menu (M15.8)
    "summary": "layout-list",  # Summary in the side menu (M16.3)
    "look-back": "history",  # Look back in the side menu (Enterprise Edition, 17 Nov 2026)
    "discover": "telescope",  # Discover in the side menu (Enterprise Edition, 17 Nov 2026)
    "file": "file-text",
    "sheet": "sheet",
    "table": "table-2",
    "menu": "menu",
    "eye": "eye",
    "eye-off": "eye-off",
    "flag": "flag",  # the Action plan in the side menu (owner, 22 Nov 2026)
    "clock": "clock",
    "play": "circle-play",  # Watch tutorials in the sample company's bar (owner, 13 Dec 2026)
    "audit": "clock",  # the Audit log's menu icon (0.35.0; kept when the sprite is rebuilt)
    "chat": "message-square",
    "satellite": "satellite-dish",  # External Signals: its menu item and Home cards (owner, 25 Nov 2026)
    "signal-fuel": "droplet",  # External Signals 2.1: a Home card's picture by category
    "signal-rain": "cloud-rain",  # External Signals 2.1: a Home card's picture by category
    "signal-currency": "banknote",  # External Signals 2.1: a Home card's picture by category
    "signal-metal": "pickaxe",  # External Signals 2.1: a Home card's picture by category
    "signal-crop": "wheat",  # External Signals 2.1: a Home card's picture by category
    "signal-rate": "percent",  # External Signals 2.1: a Home card's picture by category
    # External Signals 2.0 step 2 (owner, 26 Nov 2026): the new kinds of catalogue line
    "signal-market": "shopping-cart",  # a market's demand: retail sales, business cycle
    "signal-industry": "factory",  # production and output
    "signal-trade": "ship",  # a country's imports and exports
    "signal-price": "tag",  # producer and consumer prices
    "signal-calendar": "calendar-days",  # festival months and working days
    "signal-bank": "landmark",  # central-bank and market rates, bond yields
    "signal-shares": "chart-candlestick",  # share prices
    "signal-power": "zap",  # electricity demand and generation
    "signal-heat": "thermometer",  # temperature
    "send": "send",
    "link": "link",
    "undo": "undo-2",
    "company": "building-2",
    "bell": "bell",
    "ok": "circle-check",
    "error": "circle-x",
    "loading": "loader-circle",
    # Home's lights (owner, 16 Nov 2026): one icon per light
    "plug": "plug",
    "columns": "columns-3",
    "volume": "chart-column",
    "run": "moon",
    "numbers": "calculator",
    "findings": "scan-search",
    "forecast": "trending-up",
    "checked": "shield-check",
    "next": "calendar-clock",
}
MODERN_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"
)


def get(url: str, ua: str = "othor-vendor") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=60) as r:
        return bytes(r.read())


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--only",
        choices=["htmx", "alpine", "fonts", "site-fonts", "icons", "relink-fonts"],
        action="append",
    )
    parts = set(ap.parse_args().only or ["htmx", "alpine", "fonts", "icons"])
    path = STATIC / "MANIFEST.json"
    manifest: dict[str, dict[str, str]] = json.loads(path.read_text()) if path.exists() else {}

    def save(rel: str, data: bytes, src: str) -> None:
        file = STATIC / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        manifest[rel] = {"sha256": hashlib.sha256(data).hexdigest(), "source": src}

    if "htmx" in parts:
        save("js/htmx.min.js", get(HTMX), HTMX)
    if "alpine" in parts:
        save("js/alpine-csp.min.js", get(ALPINE), ALPINE)
    if "fonts" in parts:
        fonts(save)
    if "site-fonts" in parts:
        _site_fonts()
    if "icons" in parts:
        icons(save)
    path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    if parts & {"fonts", "site-fonts", "relink-fonts"}:
        relink_fonts()
    print(f"{len(manifest)} files")


def relink_fonts() -> None:
    """Site speed (8 Dec 2026): Google serves one variable file for every weight of a family and
    range, so the same bytes were saved (and downloaded) up to four times under four names. Each
    font stylesheet now points every rule at the first file with those bytes, with `?v=<sha8>` so
    it is cached for a year (web/app.py HashedStatic). The copies no longer linked stay (the demo
    deck links some by path). Offline: reads only the files already here."""
    site_static = STATIC.parents[2] / "othor_site" / "static"
    folders = {
        "/static/fonts/site/": site_static / "fonts" / "site",
        "/static/fonts/": STATIC / "fonts",
    }
    # one choice of file per content across both stylesheets: the app's first, then the site's
    first: dict[str, str] = {}
    sheets = ((STATIC, "css/fonts.css"), (site_static, "site/fonts-site.css"))
    for root, rel in sheets:
        css = (root / rel).read_text()

        def to(m: re.Match[str]) -> str:
            url = m.group(1).split("?", 1)[0]
            prefix = next(p for p in folders if url.startswith(p))
            data = (folders[prefix] / url[len(prefix) :]).read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            chosen = first.setdefault(sha, url)
            return f"url({chosen}?v={sha[:8]})"

        css = re.sub(r"url\((/static/fonts/[^)]+)\)", to, css)
        (root / rel).write_text(css)
        manifest_path = root / "MANIFEST.json"
        manifest = json.loads(manifest_path.read_text())
        manifest[rel]["sha256"] = hashlib.sha256(css.encode()).hexdigest()
        manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


def _site_fonts() -> None:
    """The website's fonts go into the private website plug-in (M20.2): othor_site/static, its
    own MANIFEST.json, served at the same URLs (/static/fonts/site/…, /static/site/…)."""
    static = STATIC.parents[2] / "othor_site" / "static"
    path = static / "MANIFEST.json"
    manifest: dict[str, dict[str, str]] = json.loads(path.read_text()) if path.exists() else {}

    def save(rel: str, data: bytes, src: str) -> None:
        rel = "site/fonts-site.css" if rel == "css/fonts-site.css" else rel
        file = static / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        manifest[rel] = {"sha256": hashlib.sha256(data).hexdigest(), "source": src}

    site_fonts(save)
    path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


def fonts(save: Any) -> None:
    # Web fonts: woff2 per unicode range, as Google serves them to modern browsers.
    css = get(f"https://fonts.googleapis.com/css2?{FAMILIES}&display=swap", MODERN_UA).decode()
    out = []
    for i, block in enumerate(re.findall(r"/\* [^*]+ \*/\s*@font-face \{[^}]+\}", css)):
        url = re.search(r"url\((https://[^)]+)\)", block)
        assert url
        family = re.search(r"font-family: '([^']+)'", block)
        weight = re.search(r"font-weight: (\d+)", block)
        assert family and weight
        rel = f"fonts/{family.group(1).replace(' ', '')}-{weight.group(1)}-{i:02d}.woff2"
        save(rel, get(url.group(1)), url.group(1))
        out.append(block.replace(url.group(1), f"/static/{rel}"))
    fonts_css = (
        "/* Self-hosted Inter and Geist Mono (SIL OFL 1.1). "
        "Generated by scripts/vendor_assets.py */\n"
    )
    save("css/fonts.css", (fonts_css + "\n".join(out) + "\n").encode(), "generated")
    # TTF for the PNG renderer (resvg reads TTF/OTF, not woff2): old UA gets full TTF files.
    css_ttf = get(f"https://fonts.googleapis.com/css2?{FAMILIES}").decode()
    for block in re.findall(r"@font-face \{[^}]+\}", css_ttf):
        url = re.search(r"url\((https://[^)]+\.ttf)\)", block)
        family = re.search(r"font-family: '([^']+)'", block)
        weight = re.search(r"font-weight: (\d+)", block)
        if url and family and weight:
            rel = f"fonts/ttf/{family.group(1).replace(' ', '')}-{weight.group(1)}.ttf"
            save(rel, get(url.group(1)), url.group(1))


def site_fonts(save: Any) -> None:
    """The website's Inter Light and JetBrains Mono: woff2 only (no chart uses them)."""
    css = get(f"https://fonts.googleapis.com/css2?{SITE_FAMILIES}&display=swap", MODERN_UA)
    out = []
    for i, block in enumerate(re.findall(r"/\* [^*]+ \*/\s*@font-face \{[^}]+\}", css.decode())):
        url = re.search(r"url\((https://[^)]+)\)", block)
        family = re.search(r"font-family: '([^']+)'", block)
        weight = re.search(r"font-weight: ([\d ]+);", block)
        assert url and family and weight
        name = family.group(1).replace(" ", "")
        rel = f"fonts/site/{name}-{weight.group(1).replace(' ', '-')}-{i:02d}.woff2"
        save(rel, get(url.group(1)), url.group(1))
        block = block.replace(url.group(1), f"/static/{rel}")
        out.append(block)
    head = "/* The website's Inter 300 and JetBrains Mono (SIL OFL 1.1). By scripts/vendor_assets.py */\n"
    save("css/fonts-site.css", (head + "\n".join(out) + "\n").encode(), "generated")


# our own icons, drawn on Lucide's 24 px grid and stroke (geometry only, like the rest)
CUSTOM_ICONS = {
    # the twelve Sweep detectors, one line icon each (owner's preview G3h, 20 Dec 2026)
    # a balance: a flat total over moves that cancel out
    "det-net-hiding-gross": '<path d="M12 4v16M7 20h10M5 7h14" /> <path d="M5 7l-3 6a3 3 0 0 0 6 0z" /> <path d="M19 7l-3 6a3 3 0 0 0 6 0z" />',
    # a step: the baseline moved and stayed
    "det-changepoint": '<path d="M2 16h8V8h12" />',
    # one large slice
    "det-concentration": '<path d="M12 3a9 9 0 1 0 9 9h-9z" /> <path d="M15 2.5a9 9 0 0 1 6.5 6.5H15z" />',
    # a line leaving its band (simplified)
    "det-forecast-breach": '<path d="M2 9h20M2 17h20" stroke-dasharray="2 3" /> <path d="M2 13h8l4-1 6-9" />',
    # a widening wave
    "det-rising-variance": '<path d="M2 12h2c1 0 1.5-1 2.5-1s1.5 2 2.5 2 1.5-4 3-4 2 6 3.5 6 2-9 4-9 2 12 3.5 12" />',
    # two lines that moved together, then split
    "det-broken-relationship": '<path d="M2 13h9" /> <path d="M2 10h9" /> <path d="M11 10c4 0 6-4 11-5" /> <path d="M11 13c4 0 6 4 11 5" />',
    # two sources that disagree
    "det-cross-source": '<ellipse cx="7" cy="6" rx="4" ry="2" /> <path d="M3 6v12c0 1.1 1.8 2 4 2s4-.9 4-2V6" /> <ellipse cx="17" cy="6" rx="4" ry="2" /> <path d="M13 6v12c0 1.1 1.8 2 4 2s4-.9 4-2V6" /> <path d="M5 12h4M15 15h4" />',
    # a row of regulars with one gone quiet
    "det-missing-records": '<circle cx="4" cy="12" r="1.6" fill="currentColor" stroke="none" /> <circle cx="9" cy="12" r="1.6" fill="currentColor" stroke="none" /> <circle cx="14.5" cy="12" r="2.2" stroke-dasharray="1.5 1.5" /> <circle cx="20" cy="12" r="1.6" fill="currentColor" stroke="none" />',
    # two waves, one behind the other
    "det-lead-lag": '<path d="M2 9c2-4 4-4 6 0s4 4 6 0" /> <path d="M9 16c2-4 4-4 6 0s4 4 6 0" />',
    # two humps over one line
    "det-bimodal-average": '<path d="M2 19h20" /> <path d="M2 19c2 0 2.5-11 5-11s3 7 5 7 2.5-7 5-7 3 11 5 11" />',
    # steps up to a limit (simplified)
    "det-process-artefact": '<path d="M3 5h18" stroke-dasharray="2 3" /> <path d="M4 19h5v-5h5v-5h5" />',
    # the outside world
    "det-outside-moved": '<circle cx="12" cy="12" r="9.5" /> <path d="M12 2.5a14 14 0 0 0 0 19 14 14 0 0 0 0-19" /> <path d="M2.5 12h19" />',
    # the home hero's "Hunt & kill" line: a ring, four outward ticks, a centre dot (owner, 19 Dec 2026)
    "reticle": '<circle cx="12" cy="12" r="7" /> <path d="M12 1.5v5M12 17.5v5M1.5 12h5M17.5 12h5" />'
    ' <circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none" />',
}


def icons(save: Any) -> None:
    """One SVG sprite: a <symbol> per icon, geometry only (stroke and size come from CSS)."""
    symbols = []
    for name, lucide in sorted(ICONS.items()):
        svg = get(LUCIDE.format(lucide)).decode()
        inner = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S)
        assert inner, lucide
        body = re.sub(r"\s+", " ", re.sub(r"<!--.*?-->", "", inner.group(1), flags=re.S)).strip()
        symbols.append(f'<symbol id="{name}" viewBox="0 0 24 24">{body}</symbol>')
    for name, body in sorted(CUSTOM_ICONS.items()):
        symbols.append(f'<symbol id="{name}" viewBox="0 0 24 24">{body}</symbol>')
    sprite = (
        '<svg xmlns="http://www.w3.org/2000/svg">'
        "<!-- Lucide icons (ISC), lucide-static@0.469.0, by scripts/vendor_assets.py -->"
        + "".join(symbols)
        + "</svg>\n"
    )
    save("icons/sprite.svg", sprite.encode(), LUCIDE.format("*"))


if __name__ == "__main__":
    main()
