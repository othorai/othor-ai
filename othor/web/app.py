# SPDX-License-Identifier: Apache-2.0
"""FastAPI app factory: one app serves the root host (othor.ai) and every company host."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from othor import __version__
from othor.connectors.sql import hostguard
from othor.core.auth import AuthService
from othor.core.config import Settings, get_settings
from othor.core.crypto import InstanceKey
from othor.core.db import make_engine, make_session_factory
from othor.core.logging import configure_logging
from othor.core.models import utcnow
from othor.mail.relay import Relay, get_relay
from othor.migrations import runner
from othor.web import errors
from othor.web.body_limit import BodyLimit
from othor.web.compress import Compress
from othor.web.context import Services
from othor.web.middleware import Edge, instrument
from othor.web.security import CsrfCookieMiddleware
from othor.web.templating import HERE

log = logging.getLogger("othor.web")
HASHED = re.compile(r"\.[0-9a-f]{8}\.(css|js)$")
IMMUTABLE = "public, max-age=31536000, immutable"
# a file without its content hash in the URL: kept 5 minutes, then checked (ETag, a 304)
SHORT = "public, max-age=300, must-revalidate"


class HashedStatic(StaticFiles):
    """Static files. A URL that carries the file's content hash, a hashed build
    (app.<sha8>.css) or `?v=<sha8>` that matches the file (templating.v), is cached for a year;
    any other static file for 5 minutes with revalidation (site speed, 8 Dec 2026)."""

    async def get_response(self, path: str, scope: Any) -> Response:
        resp = await super().get_response(path, scope)
        if resp.status_code in (200, 304):
            hashed = bool(HASHED.search(path))
            if not hashed and b"v=" in (scope.get("query_string") or b""):
                import anyio.to_thread

                hashed = await anyio.to_thread.run_sync(self._versioned, path, scope)
            resp.headers["Cache-Control"] = IMMUTABLE if hashed else SHORT
        return resp

    def _versioned(self, path: str, scope: Any) -> bool:
        from urllib.parse import parse_qs

        from othor.web.templating import file_sha8

        want = parse_qs((scope.get("query_string") or b"").decode("latin-1")).get("v", [""])[0]
        if not re.fullmatch(r"[0-9a-f]{8}", want):
            return False
        full, st = self.lookup_path(path)
        return bool(full) and st is not None and file_sha8(Path(full)) == want


class SchemaCheck:
    """Is the metadata DB at the migration head? Checked on start; while it isn't, every page
    is the maintenance page (Edge reads `schema_ok`), re-checked at most every 30 s so a
    deploy-step `othor migrate` clears it without a restart. In `dev` the start migrates."""

    EVERY = 30.0

    def __init__(self, engine: sa.Engine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings
        self.head = runner.head()
        self.ok = True
        self.at: str | None = None
        self.checked = 0.0
        self.lock = threading.Lock()

    @property
    def schema_ok(self) -> bool:
        if not self.ok and time.monotonic() - self.checked > self.EVERY:
            self.check()
        return self.ok

    def check(self) -> bool:
        with self.lock:
            self.checked = time.monotonic()
            try:
                self.at = runner.current(self.engine)
            except sa.exc.DBAPIError:
                return self.ok  # unreachable: Edge serves maintenance per request
            self.ok = self.at == self.head
            return self.ok

    def on_start(self) -> None:
        try:
            at = runner.current(self.engine)
        except sa.exc.DBAPIError:
            log.error("metadata DB unreachable on start")
            return
        if at == self.head:
            self.at, self.ok = at, True
            return
        if self.settings.env == "dev":
            log.warning("metadata DB at %s, head is %s: migrating (dev)", at, self.head)
            runner.upgrade(self.settings.db_url.get_secret_value())
            self.check()
            return
        log.error("metadata DB at %s, head is %s: run `othor migrate`", at, self.head)
        self.at, self.ok, self.checked = at, False, time.monotonic()


def create_app(
    settings: Settings | None = None,
    *,
    relay: Relay | None = None,
    clock: Callable[[], datetime] = utcnow,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()
    # plug-ins first (M20.1): the schema check counts their migration branches
    from othor.core import plugins as plugin_reg

    plugin_reg.reset()  # an app reads its own settings' plug-ins (one app per process in prod)
    loaded = plugin_reg.load(settings)
    engine = make_engine(settings.db_url.get_secret_value(), pool_pre_ping=True)
    instrument(engine)
    sf = make_session_factory(engine)
    hostguard.configure(settings, sf)  # othor.ai's source-host guard (16 Nov 2026)
    key = InstanceKey.load_or_create(
        settings.instance_key_path, allow_create=settings.env != "prod"
    )
    svc = Services(
        settings=settings,
        sf=sf,
        key=key,
        auth=AuthService(sf, key, clock=clock),
        relay=relay or get_relay(settings),
        clock=clock,
    )

    schema = SchemaCheck(engine, settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        schema.on_start()
        if settings.env != "test":  # each process's first pages without compiling (Home speed)
            from othor.web import warm_runs
            from othor.web.templating import warm_in_background

            warm_in_background()
            # 0.61 (speed): the runs people will open, loaded in the background, read only
            warm_runs.start(sf, settings, clock)
        async with AsyncExitStack() as stack:  # plug-ins' servers (0.27: the MCP server)
            for p in loaded:
                for make in p.lifespans:
                    await stack.enter_async_context(make())
            yield

    app = FastAPI(
        title="Othor AI",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.services = svc
    app.state.schema = schema
    for p in loaded:  # plug-ins' middleware (0.42), inside the core's
        for mw in p.middleware:
            app.add_middleware(mw, settings=settings)
    app.add_middleware(CsrfCookieMiddleware)
    # text responses compressed (site speed, 8 Dec 2026): inside Edge, so its headers and
    # Server-Timing ride on the response as sent; what is and isn't compressed: web/compress.py
    app.add_middleware(Compress)
    app.add_middleware(BodyLimit)  # 0.61.17: before anything reads a body
    app.add_middleware(Edge, settings=settings, state=schema)  # outermost
    errors.install(app)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> Response:
        """200 when the metadata DB answers and is at the migration head; 503 otherwise."""
        try:
            with engine.connect() as c:
                c.execute(sa.text("SELECT 1"))
        except sa.exc.DBAPIError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        if not schema.check():
            return JSONResponse({"status": "migrating"}, status_code=503)
        # the release number only (it's public on What's new; deploys check it); the database
        # kind, edition and tenancy are no longer shown to anyone (VAPT L6, 28 Nov 2026)
        return JSONResponse({"status": "ok", "version": __version__})

    @app.get("/healthz/worker", include_in_schema=False)
    def healthz_worker() -> Response:
        """The worker's heartbeat for monitors (M11b §6): 503 after 10 quiet minutes, or if it
        never beat. Separate from `/healthz`, which the load balancer uses: a stopped worker
        must not take the web out of service."""
        from othor.jobs import heartbeat

        try:
            status, at = heartbeat.state(svc.sf, svc.clock())
        except sa.exc.DBAPIError:
            return JSONResponse({"status": "unavailable"}, status_code=503)
        if at is None:
            return JSONResponse({"status": status}, status_code=503)
        age = int((svc.clock() - at).total_seconds())
        return JSONResponse(
            {"status": status, "heartbeat_age_s": age}, status_code=200 if status == "ok" else 503
        )

    @app.get("/favicon.ico", include_in_schema=False)
    @app.get("/apple-touch-icon.png", include_in_schema=False)
    def brand_icon(request: Request) -> Response:
        """The two icons browsers and phones ask for at the root, on every host (owner, 10 Nov
        2026). Made by scripts/make_brand_images.py; cached for a day."""
        from fastapi.responses import FileResponse

        name = request.url.path.lstrip("/")
        return FileResponse(
            HERE / "static" / name, headers={"Cache-Control": "public, max-age=86400"}
        )

    @app.get("/licences", include_in_schema=False)
    def licences() -> Response:
        """Third-party licences (generated at build time, shipped in the image; 5 Nov 2026)."""
        from fastapi.responses import PlainTextResponse

        for path in (Path("/app/THIRD_PARTY_LICENSES"), HERE.parents[1] / "THIRD_PARTY_LICENSES"):
            if path.is_file():
                return PlainTextResponse(path.read_text())
        return PlainTextResponse(
            "THIRD_PARTY_LICENSES is generated when the image is built (make licences).",
            status_code=404,
        )

    from othor.web.routes import (
        again,
        ask_page,
        audit,
        auth,
        big_picture,
        billing,
        bm_document,
        brief,
        chat_turn,
        google_signin,
        home,
        links,
        meta,
        model_settings,
        ontology,
        othor_chat,
        pages,
        setup,
        sources,
        summary,
        sweep,
        two_step,
    )

    @app.exception_handler(pages.Bounce)
    async def bounce(_request: Request, exc: pages.Bounce) -> Response:
        return exc.response

    # plug-ins (M20.1): their static files under /static/p/<name>/, their templates after the
    # core's, their pages before the core's catch-alls (below)
    from othor.web import templating as tpl

    # the install's outward links (M20.2), for every template
    tpl.templates.env.globals["install"] = {
        "help_url": settings.help_url.rstrip("/"),
        "legal_url": settings.legal_url.rstrip("/"),
        "support_email": settings.support_email,
        # Help on the sign-in pages: Contact us where there is a website (owner, 26 Dec 2026)
        "contact_url": settings.instance_url(None, "/contact") if settings.public_site else "",
        "trial_days": settings.trial_days if settings.signup == "open" else 0,
    }
    tpl.use_plugins([d for p in loaded for d in p.templates])
    # a template is read from disk once per process outside dev: no file check on every page
    tpl.templates.env.auto_reload = settings.env == "dev"
    for p in loaded:
        for name, folder in p.static:
            at = name if name.startswith("/") else f"/static/p/{name}"
            app.mount(at, HashedStatic(directory=str(folder)), name=f"p-{p.name}-{name}")
            tpl.register_static(at, Path(folder))
    app.mount("/static", HashedStatic(directory=str(HERE / "static")), name="static")
    if settings.env != "prod":
        from othor.web.routes import components

        app.include_router(components.router)
    app.include_router(auth.router)
    app.include_router(google_signin.router)  # Continue with Google on /signup (22 Dec 2026)
    app.include_router(two_step.router)  # two-step sign-in (0.61): /login/two-step, /account/…
    app.include_router(meta.router)  # robots.txt and sitemap.xml (M20.2; the website is a plug-in)
    app.include_router(setup.router)  # before pages: /setup/{step} is a catch-all
    app.include_router(sources.router)  # before pages: it ends with a catch-all
    app.include_router(sweep.router)  # before pages: /sweep leaves the 9a empty state
    app.include_router(again.router)  # Run again now (v0.11): before brief's /brief/{bid}
    app.include_router(brief.router)  # before pages: /brief leaves the 9a empty state
    app.include_router(home.router)  # before pages: /home leaves the 9a empty state (M10a)
    app.include_router(summary.router)  # before pages' catch-all /{area} (M16.3)
    app.include_router(big_picture.router)  # before pages' catch-all (v0.19, M19.5)
    app.include_router(bm_document.router)  # the Business Model as a document (0.42)
    app.include_router(ontology.router)  # before pages: /ontology (M10b)
    app.include_router(othor_chat.router)  # the Othor AI chat's actions (Chat 1.0, 0.26)
    app.include_router(ask_page.router)  # the Ask Othor AI page (Chat 2.0, 0.43)
    app.include_router(chat_turn.router)  # Chat 2.0 (0.43): Apply on a guided turn's draft
    app.include_router(audit.router)  # the Audit log (0.35), before pages' catch-all
    app.include_router(billing.router)  # Billing & plans (16 Dec 2026), before pages' catch-all
    from othor import billing as stripe_billing

    if stripe_billing.on(settings):  # 0.60: Checkout, the portal, the webhook; never self-hosted
        app.include_router(billing.stripe_router)
    app.include_router(model_settings.router)  # Settings › AI Model (0.37)
    app.include_router(links.router)  # recipients' signed links (no sign-in) and the mail webhook
    core_paths = {getattr(r, "path", "") for r in app.routes}
    for p in loaded:  # plug-in endpoints (0.27), an exact path each, before pages' catch-alls
        for path, endpoint in p.asgi:
            if path in core_paths:
                plugin_reg.log.error("plug-in %s refused its endpoint: %s is core", p.name, path)
                continue
            # first: an exact path of its own, ahead of every router's catch-all
            app.router.routes.insert(0, Route(path, endpoint=endpoint))
    for p in loaded:  # plug-in pages, before pages' catch-alls; a core path can't be taken
        for router in p.routers:
            taken = sorted({getattr(r, "path", "") for r in router.routes} & core_paths)
            if taken:
                plugin_reg.log.error("plug-in %s refused its pages: %s are core", p.name, taken)
                continue
            app.include_router(router)
    app.include_router(pages.router)
    return app
