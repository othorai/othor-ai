# SPDX-License-Identifier: Apache-2.0
"""Build the stylesheets with the Tailwind v4 standalone CLI (no Node anywhere).

    uv run python scripts/build_css.py           # build every target: app.<sha8>.css (+ the
                                                 # website plug-in's site.<sha8>.css if present)
    uv run python scripts/build_css.py --watch   # dev: rebuild on change (make dev runs this)

Targets (M20.2): `app` (othor/web/styles/app.css → othor/web/static/css) and, when the private
website plug-in is in the tree, `site` (othor_site/styles/site.css → othor_site/static/site/css),
each with its own manifest.json.

The CLI is downloaded once per platform into .cache/ at a pinned version and verified against
the SHA-256 from that release's sha256sums.txt (copied below); a mismatch fails the build.
The output name carries a content hash; templates find it through static/css/manifest.json.
Used by `make css`, the Dockerfile and CI. Same inputs, same bytes, same name.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import json
import os
import platform
import re
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VERSION = "v4.3.3"
SHA256 = {
    "linux-arm64": "55fd0b241214eff3de1e8ee4f22796662f2d2e7a49bcfca7477cfd0bac398195",
    "linux-x64": "dc61b3ac6b8c9ca874c0cc4c57b2409791a64c5540404ca5f5367360babc313a",
    "macos-arm64": "cdf646702987a743464dff4d9c60fd4480d1c1e73dd819a9a67f1078815dce9d",
    "macos-x64": "7922e0953f2110c05976e3bf58f14e643d90427575e766b7d433f5f80cbee7e1",
}
URL = "https://github.com/tailwindlabs/tailwindcss/releases/download/{v}/tailwindcss-{p}"
DOWNLOAD_ATTEMPTS = 3
DOWNLOAD_TIMEOUT = 120

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get("OTHOR_CSS_CACHE", ROOT / ".cache"))


@dataclass(frozen=True)
class Target:
    name: str  # the output's stem and manifest key: app → app.<sha8>.css
    source: Path
    out: Path
    # files whose words decide which component rules stay (purge); empty: nothing is dropped
    purge: tuple[Path, ...] = ()

    @property
    def manifest(self) -> Path:
        # app and site each have their folder's manifest.json; another target in the same
        # folder gets its own (web → manifest-web.json)
        return self.out / (
            "manifest.json" if self.name in ("app", "site") else f"manifest-{self.name}.json"
        )


APP = Target(
    "app", ROOT / "othor" / "web" / "styles" / "app.css", ROOT / "othor" / "web" / "static" / "css"
)
SITE = Target(
    "site",
    ROOT / "othor_site" / "styles" / "site.css",
    ROOT / "othor_site" / "static" / "site" / "css",
)
# The website's stylesheets for visitors (site speed, 8 Dec 2026): fonts, tokens, base, the app's
# components and the site's, utilities, all from othor_site/styles/web.css; then every component
# rule whose classes appear in none of the target's files is dropped (purge below). Two builds of
# the one source: `web` for every website page, `home` for the landing page alone (its templates,
# and the features popup it fetches), so a first visit to othor.ai loads only what it shows.
# The pages' templates are followed through their extends/from/import/include to the app's macros.
SITE_TEMPLATES = ROOT / "othor_site" / "templates"
SITE_WORDS = (
    ROOT / "othor_site",  # its Python (content, routes, blog, features…): the *.py at the top
    ROOT / "othor_site" / "static" / "site" / "js",  # classes its scripts set
)
WEB = Target(
    "web",
    ROOT / "othor_site" / "styles" / "web.css",
    ROOT / "othor_site" / "static" / "site" / "css",
    purge=(SITE_TEMPLATES, *SITE_WORDS, ROOT / "othor" / "web" / "static" / "js" / "othor.js"),
)
HOME = Target(
    "home",
    ROOT / "othor_site" / "styles" / "web.css",
    ROOT / "othor_site" / "static" / "site" / "css",
    purge=(
        SITE_TEMPLATES / "site" / "home.html",
        SITE_TEMPLATES / "site" / "features" / "fragment.html",
        *SITE_WORDS,
    ),
)
# /ceo-office (1 Jan 2027): the landing page's sections plus its own message form; its own build, so
# the landing page's stays as small as it is
CEO = Target(
    "ceo",
    ROOT / "othor_site" / "styles" / "web.css",
    ROOT / "othor_site" / "static" / "site" / "css",
    purge=(
        SITE_TEMPLATES / "site" / "ceo_office.html",
        SITE_TEMPLATES / "site" / "talk_form.html",
        SITE_TEMPLATES / "site" / "features" / "fragment.html",
        *SITE_WORDS,
    ),
)
TARGETS = [t for t in (APP, SITE, WEB, HOME, CEO) if t.source.exists()]
# kept for callers that read them (the app's stylesheet)
SOURCE, OUT, MANIFEST = APP.source, APP.out, APP.manifest


def current_platform() -> str:
    osname = {"darwin": "macos", "linux": "linux"}.get(sys.platform)
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(
        platform.machine().lower()
    )
    if not osname or not arch:
        raise SystemExit(f"no Tailwind standalone build for {sys.platform}/{platform.machine()}")
    return f"{osname}-{arch}"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(url: str) -> bytes:
    """Retry transient download failures; leave verification to cli()."""
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT) as response:
                return response.read()
        except (OSError, http.client.IncompleteRead) as exc:
            retryable = not isinstance(exc, urllib.error.HTTPError) or (
                exc.code in (408, 429) or 500 <= exc.code < 600
            )
            if not retryable or attempt == DOWNLOAD_ATTEMPTS:
                raise SystemExit(
                    f"Tailwind download failed after {attempt} attempt(s): {exc}. "
                    "Check network/DNS access to GitHub, then retry the CSS build."
                ) from None
            delay = 2 ** (attempt - 1)
            print(
                f"Tailwind download attempt {attempt}/{DOWNLOAD_ATTEMPTS} failed: {exc}; "
                f"retrying in {delay}s",
                file=sys.stderr,
            )
            time.sleep(delay)
    raise AssertionError("unreachable")


def cli(plat: str | None = None) -> Path:
    """The verified binary, downloaded once."""
    plat = plat or current_platform()
    want = SHA256[plat]
    path = CACHE / f"tailwindcss-{VERSION}-{plat}"
    if not path.exists() or sha256(path) != want:
        CACHE.mkdir(parents=True, exist_ok=True)
        url = URL.format(v=VERSION, p=plat)
        print(f"downloading {url}", file=sys.stderr)
        data = download(url)
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            raise SystemExit(f"checksum mismatch for tailwindcss {VERSION} {plat}: {got}")
        tmp = path.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.chmod(tmp.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        tmp.replace(path)
    return path


def compile_css(plat: str | None = None, t: Target = APP) -> bytes:
    binary = cli(plat)
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / f"{t.name}.css"
        subprocess.run(  # noqa: S603 - our verified binary, fixed arguments
            [str(binary), "-i", str(t.source), "-o", str(tmp), "--minify"],
            check=True,
            cwd=ROOT,
            capture_output=True,
        )
        data = tmp.read_bytes()
    return purge(data, t.purge) if t.purge else data


# --- purge (site speed, 8 Dec 2026) -----------------------------------------------------------
# Tailwind keeps every rule written in a stylesheet; only utilities are made from what templates
# use. For the website's stylesheet the rules inside `@layer components` are kept only when every
# class they need appears, as a word, in one of the target's files (templates, Python, scripts),
# lower-cased, or as two or three words of a phrase joined by "-" (a filter's class). A class made
# by joining a prefix to a value ('is-' ~ state, f"tone-{x}", "h-r{{ i }}") keeps every class
# with that prefix. othor_site/tests/test_speed.py checks every rendered page against this. Classes inside :not(), :is(), :where() and :has() are not required, and
# a rule is kept whole when any of its selectors is. Standard library only: the image's css stage
# has no packages. Same inputs, same bytes.
_WORD = re.compile(r"[A-Za-z_][\w-]*")
_PREFIX = re.compile(r"([A-Za-z][\w-]*)(?:\{|['\"]\s*[~+]|\$\{)")
_PHRASE = re.compile(r"[A-Za-z]+(?: [A-Za-z]+){1,2}")
_FUNC = re.compile(r":(?:not|is|where|has|nth-child|nth-last-child)\(")
_CLASS = re.compile(r"\.((?:\\.|[\w-])+)")
_SUFFIXES = {".html", ".py", ".js", ".md", ".txt", ".json", ".svg"}


TEMPLATE_DIRS = (SITE_TEMPLATES, ROOT / "othor" / "web" / "templates")
_USES = re.compile(r"\{%-?\s*(?:from|import|include|extends)\s+[\"']([^\"']+)[\"']")


def _template(name: str) -> list[Path]:
    """The file(s) a template name points at; a name that ends in "/" (an include joined with
    a value) is the whole folder."""
    for d in TEMPLATE_DIRS:
        p = d / name
        if name.endswith("/") and p.is_dir():
            return sorted(p.rglob("*.html"))
        if p.is_file():
            return [p]
    return []


def _source_files(paths: tuple[Path, ...]) -> list[Path]:
    """The files whose words count: each named file, each folder's files (a templates folder in
    full, a package folder at its top only), and every template a template uses, transitively."""
    out: set[Path] = set()
    todo: list[Path] = []
    for p in paths:
        if p.is_file():
            todo.append(p)
        elif p.is_dir():
            deep = p.name in ("templates", "js")
            files = p.rglob("*") if deep else p.glob("*")
            todo += [f for f in files if f.is_file() and f.suffix in _SUFFIXES]
    while todo:
        f = todo.pop()
        if f in out or "tests" in f.parts:
            continue
        out.add(f)
        if f.suffix == ".html":
            for name in _USES.findall(f.read_text(errors="ignore")):
                todo += _template(name)
    return sorted(out)


def words(paths: tuple[Path, ...]) -> tuple[set[str], tuple[str, ...]]:
    """Every word in the files, and every prefix a class is made from."""
    seen: set[str] = set()
    prefixes: set[str] = set()
    for f in _source_files(paths):
        text = f.read_text(errors="ignore")
        seen.update(_WORD.findall(text))
        # a value turned into a class by a filter: "Not determinable" | lower | replace(" ", "-")
        seen.update(w.lower() for w in _WORD.findall(text))
        for phrase in _PHRASE.findall(text):
            parts = phrase.lower().split()
            seen.update(
                "-".join(parts[i:j])
                for i in range(len(parts))
                for j in range(i + 2, len(parts) + 1)
            )
        # "is-" ~ x, or "h-r{{ i }}"; a bare word before a value ("site{{ ' x' }}") is a class
        # of its own, not a prefix
        prefixes.update(p for p in _PREFIX.findall(text) if "-" in p)
    return seen, tuple(sorted(prefixes))


def _split(css: str) -> list[tuple[str, str | None]]:
    """Top-level items of a stylesheet: (prelude, block) or (statement, None)."""
    items: list[tuple[str, str | None]] = []
    i, n, start, depth, brace = 0, len(css), 0, 0, 0
    while i < n:
        c = css[i]
        if c == "\\":
            i += 2
            continue
        if c in "\"'":
            j = i + 1
            while j < n and css[j] != c:
                j += 2 if css[j] == "\\" else 1
            i = j + 1
            continue
        if c == "/" and css.startswith("/*", i):
            end = css.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        if c == "{":
            if depth == 0:
                brace = i
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                items.append((css[start:brace].strip(), css[brace + 1 : i]))
                start = i + 1
        elif c == ";" and depth == 0:
            items.append((css[start:i].strip(), None))
            start = i + 1
        i += 1
    if css[start:].strip():
        items.append((css[start:].strip(), None))
    return items


def _selectors(prelude: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for c in prelude:
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        if c == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += c
    return [*out, cur]


def _required(selector: str) -> list[str]:
    """The classes a selector needs: not those inside :not()/:is()/…, nor in [attributes]."""
    s = re.sub(r"\[[^\]]*\]", "", selector)
    while (m := _FUNC.search(s)) is not None:
        depth, j = 1, m.end()
        while j < len(s) and depth:
            depth += {"(": 1, ")": -1}.get(s[j], 0)
            j += 1
        s = s[: m.start()] + s[j:]
    return [c.replace("\\", "") for c in _CLASS.findall(s)]


def _purge_block(css: str, keep: Any, purging: bool) -> str:
    out: list[str] = []
    for prelude, block in _split(css):
        if block is None:
            out.append(prelude + ";")
            continue
        if prelude.startswith("@"):
            name = prelude[1:].split(None, 1)[0].split("(")[0]
            if name in ("media", "supports", "container", "layer", "scope"):
                inner_purge = purging or (name == "layer" and prelude.split()[-1] == "components")
                inner = _purge_block(block, keep, inner_purge)
                if inner or not inner_purge:
                    out.append(f"{prelude}{{{inner}}}")
                continue
            out.append(f"{prelude}{{{block}}}")  # @font-face, @keyframes, @property: as written
            continue
        if purging and not any(all(keep(c) for c in _required(sel)) for sel in _selectors(prelude)):
            continue
        out.append(f"{prelude}{{{block}}}")
    return "".join(out)


def purge(data: bytes, sources: tuple[Path, ...]) -> bytes:
    seen, prefixes = words(sources)

    def keep(cls: str) -> bool:
        return cls in seen or cls.startswith(prefixes)

    return (_purge_block(data.decode(), keep, False) + "\n").encode()


def write_manifest(manifest_path: Path, content: str) -> None:
    """Atomically write the manifest JSON.

    Creates a temp file in the same directory as the destination (so os.replace
    stays on one filesystem), closes it, sets read permissions for the application,
    then replaces the destination. Cleans up the temp file on failure.
    This lets a non-root `make css` replace a manifest that the Docker watcher
    wrote as root (the Docker css service runs as root).
    """
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=manifest_path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, manifest_path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def shipped(t: Target = APP) -> Path | None:
    """The stylesheet the manifest points at, if both exist and it isn't empty."""
    if not t.manifest.exists():
        return None
    rel = json.loads(t.manifest.read_text()).get(f"{t.name}.css", "")
    path = t.out.parent / rel
    return path if rel and path.exists() and path.stat().st_size > 0 else None


def check(plat: str | None = None) -> int:
    """M12b: fail when a stylesheet is missing or stale (built from older templates or CSS).
    Rebuilds into memory and compares bytes with what each manifest points at."""
    return max(_check(plat, t) for t in TARGETS)


def _check(plat: str | None, t: Target) -> int:
    path = shipped(t)
    if path is None:
        print(
            "css: missing (run `make css`; the image builds it in its css stage)", file=sys.stderr
        )
        return 1
    if path.name == f"{t.name}.dev.css":
        print("css: the manifest points at the dev watch build; run `make css`", file=sys.stderr)
        return 1
    if compile_css(plat, t) != path.read_bytes():
        print(f"css: {path.name} is stale; run `make css`", file=sys.stderr)
        return 1
    print(f"css: {path.name} is current")
    return 0


def build(plat: str | None = None) -> Path:
    for t in TARGETS[1:]:
        _build(plat, t)
    return _build(plat, APP)


def _build(plat: str | None, t: Target) -> Path:
    data = compile_css(plat, t)
    name = f"{t.name}.{hashlib.sha256(data).hexdigest()[:8]}.css"
    t.out.mkdir(parents=True, exist_ok=True)
    for old in t.out.glob(f"{t.name}.*.css"):
        if old.name != name:
            old.unlink()
    (t.out / name).write_bytes(data)
    write_manifest(t.manifest, json.dumps({f"{t.name}.css": f"css/{name}"}, indent=2) + "\n")
    print(f"css/{name} ({len(data):,} bytes)")
    return t.out / name


def watch(plat: str | None = None) -> None:
    """Dev: fixed names (app.dev.css, site.dev.css) rebuilt on change; the manifests point at
    them. The site's watcher runs in the background beside the app's."""
    binary = cli(plat)
    procs = []
    for t in TARGETS:
        t.out.mkdir(parents=True, exist_ok=True)
        write_manifest(
            t.manifest,
            json.dumps({f"{t.name}.css": f"css/{t.name}.dev.css"}, indent=2) + "\n",
        )
        cmd = [
            str(binary),
            "-i",
            str(t.source),
            "-o",
            str(t.out / f"{t.name}.dev.css"),
            "--watch=always",
        ]
        procs.append(subprocess.Popen(cmd, cwd=ROOT))  # noqa: S603 - our verified binary
    for p in procs:
        p.wait()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--platform", choices=sorted(SHA256), help="default: this machine")
    ap.add_argument("--fetch-only", action="store_true", help="download and verify only")
    ap.add_argument(
        "--check", action="store_true", help="fail if the built CSS is missing or stale"
    )
    args = ap.parse_args()
    if args.check:
        raise SystemExit(check(args.platform))
    if args.fetch_only:
        print(cli(args.platform))
    elif args.watch:
        watch(args.platform)
    else:
        build(args.platform)


if __name__ == "__main__":
    main()
