# SPDX-License-Identifier: Apache-2.0
"""Every colour the app's pages paint is a theme token (#236), so a dark theme (#237) changes only
theme.css. The guard reads every app stylesheet but theme.css, the app's page templates (style=
attributes, <style> blocks and colour attributes such as fill="…") and the app's own scripts.

A fixed hex or rgba() may appear only where a custom property of the weather panels (--wx-*) is
defined: those are tokens of their own. Emails and PDFs stay light and keep their own colours
(templates under mail/, email_templates/ and pdf/ are not read); so do the public website
(othor_site) and the charts, which read theme.css themselves (othor/charts/tokens.py).

Backgrounds name their role (dark mode part 1b, 15 Dec 2026): page, card, raised, field or
control, the inverse pair, or the letterbox; never ink and never a raw white."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STYLES = ROOT / "othor" / "web" / "styles"
TEMPLATES = [ROOT / "othor" / "web" / "templates", *sorted((ROOT / "othor_ee").glob("*/templates"))]
SCRIPTS = ROOT / "othor" / "web" / "static" / "js"
FIXED = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(")
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
LOCAL_OK = ("--wx-",)  # local custom properties that may hold a fixed colour
SKIP_DIRS = {"mail", "email_templates", "pdf"}
ATTR = re.compile(
    r"""\b(?:fill|stroke|stop-color|color|bgcolor)=["']\s*(#[0-9a-fA-F]{3,8}|rgba?\()"""
)
STYLE_ATTR = re.compile(r"""\bstyle=["']([^"']*)["']""")
STYLE_BLOCK = re.compile(r"<style[^>]*>(.*?)</style>", re.S)
BACKGROUND = re.compile(r"^\s*background(?:-color)?\s*:")
NOT_A_ROLE = re.compile(r"var\(--color-(?:ink|white|bg|on-strong)\)")


def _css_bad(css: str, where: str) -> list[str]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    bad = []
    for sel, body in RULE.findall(css):
        for decl in body.split(";"):
            prop = decl.split(":", 1)[0].strip()
            if prop.startswith("--") and (prop.startswith(LOCAL_OK) or not FIXED.search(decl)):
                continue
            if FIXED.search(decl):
                bad.append(f"{where}: {sel.strip()[:60]} {{ {decl.strip()[:80]} }}")
    return bad


def _stylesheets() -> list[Path]:
    return sorted(p for p in STYLES.glob("*.css") if p.name != "theme.css")


def _templates() -> list[Path]:
    out = []
    for root in TEMPLATES:
        for p in root.rglob("*.html"):
            if not SKIP_DIRS & set(p.relative_to(root).parts):
                out.append(p)
    return sorted(out)


def _fixed() -> list[str]:
    bad = []
    for p in _stylesheets():
        bad += _css_bad(p.read_text(), p.name)
    for p in _templates():
        text = p.read_text()
        rel = p.relative_to(ROOT)
        for block in STYLE_BLOCK.findall(text):
            bad += _css_bad(block, str(rel))
        for decls in STYLE_ATTR.findall(text):
            if FIXED.search(decls):
                bad.append(f'{rel}: style="{decls[:80]}"')
        bad += [f"{rel}: {m.group(0)[:60]}" for m in ATTR.finditer(text)]
    for p in sorted(SCRIPTS.glob("*.js")):
        if p.name.endswith(".min.js"):
            continue  # vendor files (htmx, Alpine): not ours
        for m in re.finditer(r"""["'](#[0-9a-fA-F]{3,8}|rgba?\([^"']*)["']""", p.read_text()):
            bad.append(f"{p.name}: {m.group(0)[:60]}")
    return bad


def _backgrounds_without_a_role() -> list[str]:
    bad = []
    for p in _stylesheets():
        css = re.sub(r"/\*.*?\*/", "", p.read_text(), flags=re.S)
        for sel, body in RULE.findall(css):
            for decl in body.split(";"):
                if BACKGROUND.search(decl) and NOT_A_ROLE.search(decl):
                    bad.append(f"{p.name}: {sel.strip()[:60]} {{ {decl.strip()[:80]} }}")
    return bad


def test_every_colour_is_a_token() -> None:
    assert _fixed() == []


def test_every_background_names_its_role() -> None:
    """Data keys and swatches that show the charts' neutral ink are the one exception: they
    follow the charts, so they name the data colour."""
    allowed = {".swatch.neutral", ".bp-key", ".fc-dot.is-ink"}
    bad = [
        b
        for b in _backgrounds_without_a_role()
        if b.split(": ", 1)[1].split(" {")[0] not in allowed
    ]
    assert bad == []


def test_the_guard_sees_a_fixed_colour(tmp_path, monkeypatch) -> None:
    styles, tpl, js = tmp_path / "styles", tmp_path / "templates", tmp_path / "js"
    for d in (styles, tpl / "pdf", js):
        d.mkdir(parents=True)
    (styles / "theme.css").write_text(":root { --color-ink: #1F2A37; }")
    (styles / "components.css").write_text(
        ".a { --wx-panel: #E6E9F0; color: var(--color-ink); }\n"
        ".b { background: #FAFCFE; }\n.c { box-shadow: 0 1px 2px rgba(16, 32, 44, .04); }\n"
        ".d { --my-own: #123456; }"
    )
    (styles / "base.css").write_text(".e { color: #333; }")
    (tpl / "page.html").write_text(
        '<p style="color:#ABCDEF">x</p><svg><path stroke="#1F2A37"/></svg>'
        "<style>.f { background: rgb(1, 2, 3); }</style>"
    )
    (tpl / "pdf" / "report.html").write_text('<p style="color:#ABCDEF">light only</p>')
    (js / "othor.js").write_text("el.style.color = '#ff0000';")
    (js / "htmx.min.js").write_text("x='#000'")
    import sys

    mod = sys.modules[__name__]
    monkeypatch.setattr(mod, "STYLES", styles)
    monkeypatch.setattr(mod, "TEMPLATES", [tpl])
    monkeypatch.setattr(mod, "SCRIPTS", js)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    found = _fixed()
    assert [f.split(": ", 1)[0] for f in found] == [
        "base.css",
        "components.css",
        "components.css",
        "components.css",
        "templates/page.html",
        "templates/page.html",
        "templates/page.html",
        "othor.js",
    ]
    (styles / "components.css").write_text(
        ".g { background: var(--color-ink); }\n.h { background: var(--color-card); }"
    )
    assert [b.split(": ", 1)[1].split(" {")[0] for b in _backgrounds_without_a_role()] == [".g"]
