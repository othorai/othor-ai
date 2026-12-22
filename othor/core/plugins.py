# SPDX-License-Identifier: Apache-2.0
"""Plug-ins (M20.1, v0.20): how code outside the core extends Othor AI.

The core never names a plug-in. It loads every installed package in the `othor.plugins`
entry-point group, plus any `pkg.mod:factory` listed in OTHOR_PLUGINS (tests, self-host
customisation); OTHOR_PLUGINS=none turns them all off. Each factory takes the Settings and
returns a `Plugin`, every part optional:

- `routers`, `static`, `templates`: pages of its own (included before the core's catch-alls);
  a static entry is mounted at `/static/p/<name>/`, or at `<name>` itself when it starts with
  "/" (the website keeps its URLs, M20.2);
- `root_page`, `indexable`: a website's landing on the root host and its indexable pages;
- `nav`: side-menu items, in the company group above Setup unless they configure the install;
- `finding_tabs` (0.45): tabs of the finding panel, after its own five or right after the one
  each names (Sweep's and the brief's panel alike), each with a link on Sweep's rows and the
  brief's items when it names one;
- `fragments`: content for named slots inside the open features ("settings.company.advanced",
  "sources.add.kinds", …), so an enterprise feature can extend an open one;
- `connectors`: data-source kinds; `jobs`, `cli`, `prompts`, `models`, `migrations`;
- `on_load(settings)`: anything else at start: importing its detectors so they `register()`,
  `othor.ontology.types.register_body()` for its record types (the core layer can't import
  them itself), and the registries of Advanced Intelligence Phase 0 (17 Nov 2026):
  `othor.engine.proposals.register_proposal` (a Home proposal kind),
  `othor.engine.orchestrator.register_run_input` (a stored run input that replay reads, never
  fetches), `othor.engine.detect.register_pool` with `Spec.pool` (its own Benjamini–Hochberg
  pool), `othor.ontology.compiler.build.register_compiler` (its records' part of the spec) and
  `othor.briefs.sections.register_brief_section` (a brief section beside the ranked four);
- `after_scan(session, company_id, source_id)`: work after a source's scan (next to the
  core's split offers); `after_seal(worker_ctx, company_id, run_id)`: work after a run is sealed
  done or partial (no model needed);
  `ticks(worker_ctx)`: functions on the worker's minute loop, each idempotent. Each is guarded:
  a failing hook is logged and never fails the scan, run or loop;
- `hosts`: extra outbound hosts its fetches may reach (`othor.core.http`), listed on System
  Health;
- `host_redirects` (23 Nov 2026): a sub-domain of the base domain the plug-in answers with a
  301 to the root host, before any company routing (`blog` → the website's own pages); the
  function takes the request's path and query and returns a path on the root host;
- `asgi`, `lifespans` (0.27): an ASGI endpoint at an exact path for a protocol of its own (the
  MCP server at `/mcp`), and context managers held open for the app's lifetime;
- `middleware` (0.42): pure-ASGI middleware classes, each built as `cls(app, settings=…)`,
  inside the core's (the edge and the CSRF cookie stay outermost). They see every request; one
  that raises is the plug-in's bug, so keep them small and guarded (the website's own visit
  count, othor_site.visitors).

A plug-in that fails to load is logged and skipped: the app always starts. A plug-in may not
replace a core job kind, connector kind or path. Plug-ins run with the app's full trust (only
installed packages and the operator's own OTHOR_PLUGINS load; docs/security.md).
"""

from __future__ import annotations

import importlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

log = logging.getLogger("othor.plugins")

GROUP = "othor.plugins"
# job kinds the core owns (othor/jobs/runner.py); a plug-in can't replace one
CORE_JOBS = frozenset(
    {
        "scan",
        "read",
        "label",
        "upload",
        "draft",
        "business",
        "chat",
        "run",
        "deliver",
        "alert",
        "export",
        "replay",
    }
)
CORE_CONNECTORS = frozenset(
    {
        "postgres",
        "mysql",
        "gsheets",
        "sqlserver",
        "oracle",
        "snowflake",
        "bigquery",
        "redshift",
        "clickhouse",
    }
)


@dataclass(frozen=True)
class NavItem:
    key: str
    label: str
    href: str
    icon: str
    # "company" (above Setup), "enterprise" (its own group between them, shown only when it has
    # an item: owner, 27 Nov 2026, option D2) or "setup"
    group: str = "company"
    after: str | None = None  # the core item it follows; None = the group's end
    tag: str | None = None  # "ee": the Enterprise Edition tag beside the label (17 Nov 2026)
    # a count beside the label (new things to look at); (session, company) -> int, 0 = none
    badge: Callable[[Any, Any], int] | None = None
    # 0.47: first in its group, above the core's and other plug-ins' items (Data Spy, first in
    # the Enterprise group, above Look back: owner, 3 Dec 2026); `after` is then ignored
    first: bool = False
    # plans (16 Dec 2026): the Enterprise Edition feature the item belongs to (set by othor_ee
    # when it loads); where the company's plan doesn't include it, the item shows its plan's tag
    feature: str | None = None


@dataclass(frozen=True)
class Fragment:
    slot: str
    template: str
    context: Callable[..., dict[str, Any] | None] | None = None
    # a settings or sources form field this fragment saves: field -> handler(session, company,
    # value, actor) returning (before, after) for the event row
    fields: dict[str, Callable[..., tuple[Any, Any]]] = field(default_factory=dict)


@dataclass(frozen=True)
class FindingTab:
    """A tab of the finding panel (0.45, Data Spy), after the panel's own tabs. `body(rv,
    session, finding)` returns the tab's context (the panel's `body`), shown by `template`;
    `link`: words for a link to it on Sweep's rows and the brief's items ("Why?"), "" for none;
    `after`: the panel's own tab it follows ("finding": second, right after Finding), "" for after
    the panel's own tabs."""

    key: str
    label: str
    template: str
    body: Callable[[Any, Any, dict[str, Any]], dict[str, Any]]
    link: str = ""
    after: str = ""
    # 0.47: findings this tab shows something else for on Sweep's rows, the brief's items and the
    # panel: (session) -> {fingerprint: words} ("Case open", Data Spy's open cases), shown as a
    # chip in place of the link that names `replaces`, opening this tab; None for none
    chips: Callable[[Any], dict[str, str]] | None = None
    replaces: str = ""
    # #468 (the demo review, owner 21 Dec 2026): the detectors this tab has nothing for (a pair
    # that stopped moving together has no one change to follow); neither the tab nor its link
    # shows for their findings
    skip: tuple[str, ...] = ()

    def shows(self, detector: str | None) -> bool:
        return not detector or detector not in self.skip


@dataclass(frozen=True)
class Plugin:
    name: str
    routers: tuple[Any, ...] = ()
    static: tuple[tuple[str, Path], ...] = ()
    templates: tuple[Path, ...] = ()
    # folders holding its components*.css: their classes are components to el() (M20.2)
    styles: tuple[Path, ...] = ()
    nav: tuple[NavItem, ...] = ()
    fragments: tuple[Fragment, ...] = ()
    connectors: tuple[Any, ...] = ()
    jobs: dict[str, Callable[..., Any]] = field(default_factory=dict)
    cli: tuple[tuple[str, Any], ...] = ()
    prompts: tuple[Path, ...] = ()
    models: tuple[str, ...] = ()
    migrations: Path | None = None
    on_load: Callable[[Any], None] | None = None
    # M20.2: the page "/" shows on the root host when the public site is on (a website's
    # landing), and the paths search engines may index (everything else is noindex)
    root_page: Callable[[Any], Any] | None = None
    indexable: Callable[[], list[str]] | None = None
    # Advanced Intelligence Phase 0 (17 Nov 2026): lifecycle hooks and outbound hosts
    after_scan: tuple[Callable[[Any, Any, Any], None], ...] = ()
    after_seal: tuple[Callable[[Any, Any, Any], None], ...] = ()
    ticks: tuple[Callable[[Any], None], ...] = ()
    hosts: frozenset[str] = frozenset()
    # 0.27 (Othor MCP): raw ASGI endpoints at exact paths (a protocol the plug-in speaks itself,
    # e.g. `/mcp`), and async context managers the app enters for its lifetime (their servers'
    # task groups). A core path can't be taken.
    asgi: tuple[tuple[str, Any], ...] = ()
    lifespans: tuple[Callable[[], Any], ...] = ()
    # 0.29: Ask subjects of its own ("ask:discover:collections"): prefix -> about(session,
    # subject) returning {"title", "about" (names only, for the model), "opening"} or None
    ask_subjects: tuple[tuple[str, Callable[[Any, str], dict[str, Any] | None]], ...] = ()
    # 23 Nov 2026: label -> fn(path, query) -> a path on the root host, for `<label>.<base>`
    host_redirects: tuple[tuple[str, Callable[[str, str], str]], ...] = ()
    # 0.42: ASGI middleware classes, built as cls(app, settings=settings), inside the core's
    middleware: tuple[Any, ...] = ()
    # 0.45: tabs of the finding panel (Data Spy's Why? and Is it the data?)
    finding_tabs: tuple[FindingTab, ...] = ()
    # 22 Dec 2026 (sign up first, othor.ai's sample company): more ways to start on the choose
    # step after the code, (request) -> extra context for pages/signup_choose.html (its
    # `sample_way` template and what it shows), or None for the own-company form alone (never
    # with an invitation)
    signup_choose: Callable[[Any], dict[str, Any] | None] | None = None


_loaded: tuple[Plugin, ...] | None = None
_settings: Any = None


def reset() -> None:
    """Forget what was loaded (tests)."""
    global _loaded, _settings
    _loaded = None
    _settings = None


def settings() -> Any:
    """The settings the plug-ins were loaded with (the app's), or None before `load`."""
    return _settings


def _factories(spec: str) -> list[tuple[str, Callable[[Any], Plugin] | None]]:
    out: list[tuple[str, Callable[[Any], Plugin] | None]] = []
    if spec.strip().lower() == "none":
        return out
    for ep in sorted(entry_points(group=GROUP), key=lambda e: e.name):
        try:
            out.append((f"{ep.name} ({ep.value})", ep.load()))
        except Exception:
            log.exception("plug-in %s couldn't be imported; skipped", ep.value)
    for ref in (x.strip() for x in spec.split(",")):
        if not ref:
            continue
        mod, _, attr = ref.partition(":")
        try:
            out.append((ref, getattr(importlib.import_module(mod), attr or "plugin")))
        except Exception:
            log.exception("plug-in %s couldn't be imported; skipped", ref)
            out.append((ref, None))
    return out


def _problem(p: Plugin, taken_jobs: set[str], taken_kinds: set[str]) -> str | None:
    clash = sorted(set(p.jobs) & (CORE_JOBS | taken_jobs))
    if clash:
        return f"job kind {', '.join(clash)} is already taken"
    kinds = {getattr(c, "kind", "") for c in p.connectors}
    clash = sorted(kinds & (CORE_CONNECTORS | taken_kinds))
    if clash:
        return f"connector kind {', '.join(clash)} is already taken"
    return None


def load(settings: Any) -> tuple[Plugin, ...]:
    """Every plug-in, once per process (the first call's settings decide)."""
    global _loaded, _settings
    if _loaded is not None:
        return _loaded
    _settings = settings
    got: list[Plugin] = []
    jobs: set[str] = set()
    kinds: set[str] = set()
    for ref, factory in _factories(str(getattr(settings, "plugins", "") or "")):
        if factory is None:
            continue
        try:
            p = factory(settings)
            problem = _problem(p, jobs, kinds)
            if problem:
                log.error("plug-in %s refused: %s", ref, problem)
                continue
            if p.on_load is not None:
                p.on_load(settings)
        except Exception:
            log.exception("plug-in %s failed to load; skipped", ref)
            continue
        jobs |= set(p.jobs)
        kinds |= {getattr(c, "kind", "") for c in p.connectors}
        got.append(p)
        log.info("plug-in %s loaded", p.name)
    _loaded = tuple(got)
    return _loaded


def loaded() -> tuple[Plugin, ...]:
    """What `load` found (empty before it ran)."""
    return _loaded or ()


# --- the parts, gathered across plug-ins ---------------------------------------------------------


def jobs() -> dict[str, Callable[..., Any]]:
    return {k: v for p in loaded() for k, v in p.jobs.items()}


def ask_about(session: Any, subject: str) -> dict[str, Any] | None:
    """A plug-in's Ask subject (0.29): its title, opening and what the model may know (names
    only); None when no plug-in owns the subject."""
    for p in loaded():
        for prefix, about in p.ask_subjects:
            if subject.startswith(prefix):
                return about(session, subject)
    return None


def is_ask_subject(subject: str) -> bool:
    return any(subject.startswith(prefix) for p in loaded() for prefix, _ in p.ask_subjects)


def nav(group: str) -> tuple[NavItem, ...]:
    return tuple(n for p in loaded() for n in p.nav if n.group == group)


def nav_all() -> tuple[NavItem, ...]:
    """Every plug-in's menu items, whichever group they sit in (a page asking whether another is
    installed: the Enterprise items moved to their own group, 27 Nov 2026)."""
    return tuple(n for p in loaded() for n in p.nav)


def fragments(slot: str) -> tuple[Fragment, ...]:
    return tuple(f for p in loaded() for f in p.fragments if f.slot == slot)


def finding_tabs() -> tuple[FindingTab, ...]:
    """Every plug-in's finding-panel tabs, in load order; a key the core uses is never taken."""
    core = {"finding", "test", "metric", "sql", "run"}
    return tuple(t for p in loaded() for t in p.finding_tabs if t.key not in core)


def connectors() -> tuple[Any, ...]:
    return tuple(c for p in loaded() for c in p.connectors)


def root_page() -> Callable[[Any], Any] | None:
    return next((p.root_page for p in loaded() if p.root_page is not None), None)


def signup_choose() -> Callable[[Any], dict[str, Any] | None] | None:
    return next((p.signup_choose for p in loaded() if p.signup_choose is not None), None)


def indexable_paths() -> list[str]:
    return [path for p in loaded() if p.indexable is not None for path in p.indexable()]


def host_redirect(label: str) -> Callable[[str, str], str] | None:
    """The plug-in that answers `<label>.<base>` with a redirect, or None."""
    for p in loaded():
        for name, fn in p.host_redirects:
            if name == label:
                return fn
    return None


def hosts() -> frozenset[str]:
    return frozenset(h for p in loaded() for h in p.hosts)


def guarded(what: str, fn: Callable[..., Any], *args: Any) -> bool:
    """Call one plug-in hook; a failure is logged, never raised (the core's work goes on)."""
    try:
        fn(*args)
    except Exception:
        log.exception("plug-in %s hook %s failed", what, getattr(fn, "__qualname__", fn))
        return False
    return True


def after_scan(session: Any, company_id: Any, source_id: Any) -> None:
    """Each plug-in's after-scan work, each in its own savepoint: one that fails is rolled back
    and logged, and the scan finishes as it would have without it."""
    for p in loaded():
        for fn in p.after_scan:
            nested = session.begin_nested()
            if guarded("after_scan", fn, session, company_id, source_id):
                nested.commit()
            else:
                nested.rollback()


def after_seal(ctx: Any, company_id: Any, run_id: Any) -> None:
    for p in loaded():
        for fn in p.after_seal:
            guarded("after_seal", fn, ctx, company_id, run_id)


def tick(ctx: Any) -> None:
    for p in loaded():
        for fn in p.ticks:
            guarded("tick", fn, ctx)


def field_handler(name: str) -> Callable[..., tuple[Any, Any]] | None:
    for p in loaded():
        for f in p.fragments:
            if name in f.fields:
                return f.fields[name]
    return None
