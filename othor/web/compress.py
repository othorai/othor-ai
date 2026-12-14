# SPDX-License-Identifier: Apache-2.0
"""Compressed text responses (site speed, 8 Dec 2026).

Brotli (the pinned `brotli` package) when the browser accepts `br`, else gzip, for text
responses only (HTML, CSS, JavaScript, SVG, JSON, XML, plain text) of at least 500 bytes. The
load balancer doesn't compress, so the app does: one image, nothing Othor-hosted in front.

What is compressed, and why (docs/security.md, "Compression"):

- **Static files** (`/static/…`): always. They are public and hold no secret. Each file is
  compressed once per process at the highest level and kept in memory (keyed by its ETag), so
  a busy page costs no CPU.
- **Pages and partials**: only for a request without a session cookie (the website, sign-in,
  a recipient's link). A signed-in page carries secrets (the CSRF token, the company's own
  figures) next to text a request can echo (a search box, a query string); compressing both in
  one response would open it to BREACH-style length guessing, so signed-in responses stay
  uncompressed, as before.
- Never compressed: a streamed response (`text/event-stream`), one already encoded, a HEAD, a
  partial (206) or empty response, and anything that isn't text (images, fonts and video are
  compressed formats already).

The whole body is collected before it is sent (no compressible response here streams); a body
over `MAX_BODY` goes out as it came. `Vary: Accept-Encoding` is set on every compressible
response, compressed or not, so a shared cache keeps the two apart; a compressed response's
ETag becomes weak (Starlette's 304 check ignores the `W/`)."""

from __future__ import annotations

import gzip
from collections import OrderedDict
from typing import Final

import anyio.to_thread
import brotli  # type: ignore[import-untyped]
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MINIMUM_SIZE: Final = 500
MAX_BODY: Final = 8 * 1024 * 1024
THREAD_OVER: Final = 64 * 1024  # bigger bodies are compressed off the event loop
CACHE_BYTES: Final = 32 * 1024 * 1024
TEXT_TYPES: Final = frozenset(
    {
        "text/html",
        "text/css",
        "text/plain",
        "text/xml",
        "text/javascript",
        "text/markdown",
        "application/javascript",
        "application/json",
        "application/ld+json",
        "application/manifest+json",
        "application/xml",
        "application/rss+xml",
        "application/atom+xml",
        "image/svg+xml",
    }
)
SESSION_COOKIES: Final = (b"othor_session=", b"__Host-othor_session=")
STATIC_PREFIX: Final = "/static/"


def choose(accept: str) -> str | None:
    """`br`, `gzip` or None, from an Accept-Encoding header (a q=0 refuses)."""
    offered: dict[str, float] = {}
    for part in accept.lower().split(","):
        name, _, params = part.strip().partition(";")
        q = 1.0
        params = params.strip()
        if params.startswith("q="):
            try:
                q = float(params[2:])
            except ValueError:
                q = 0.0
        offered[name.strip()] = q
    for enc in ("br", "gzip"):
        if offered.get(enc, offered.get("*", 0.0)) > 0:
            return enc
    return None


def encode(body: bytes, enc: str, *, best: bool) -> bytes:
    if enc == "br":
        return bytes(brotli.compress(body, quality=11 if best else 5))
    return gzip.compress(body, compresslevel=9 if best else 6, mtime=0)


class _Cache:
    """Compressed static files, least recently used out first, bounded by bytes."""

    def __init__(self, limit: int = CACHE_BYTES) -> None:
        self.limit = limit
        self.size = 0
        self.items: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()

    def get(self, key: tuple[str, str, str]) -> bytes | None:
        got = self.items.get(key)
        if got is not None:
            self.items.move_to_end(key)
        return got

    def put(self, key: tuple[str, str, str], value: bytes) -> None:
        if len(value) > self.limit // 4:
            return
        old = self.items.pop(key, None)
        if old is not None:
            self.size -= len(old)
        self.items[key] = value
        self.size += len(value)
        while self.size > self.limit and self.items:
            _, gone = self.items.popitem(last=False)
            self.size -= len(gone)


STATIC_CACHE = _Cache()


def _signed_in(headers: Headers) -> bool:
    raw = headers.get("cookie", "").encode("latin-1")
    return any(name in raw for name in SESSION_COOKIES)


class Compress:
    """ASGI middleware; sits inside Edge (so Server-Timing and the security headers are added
    to the response as sent) and outside everything else."""

    def __init__(self, app: ASGIApp, minimum_size: int = MINIMUM_SIZE) -> None:
        self.app = app
        self.minimum_size = minimum_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") == "HEAD":
            await self.app(scope, receive, send)
            return
        req = Headers(scope=scope)
        enc = choose(req.get("accept-encoding", ""))
        path: str = scope.get("path", "")
        static = path.startswith(STATIC_PREFIX)
        if enc is None or (not static and _signed_in(req)):
            await self.app(scope, receive, _vary(send))
            return
        await _Responder(self.app, enc, static=static, minimum=self.minimum_size)(
            scope, receive, send
        )


def _compressible(headers: MutableHeaders | Headers) -> bool:
    ctype = headers.get("content-type", "").split(";")[0].strip().lower()
    return ctype in TEXT_TYPES


def _vary(send: Send) -> Send:
    """Pass through, adding Vary: Accept-Encoding to a compressible response."""

    async def wrapped(message: Message) -> None:
        if message["type"] == "http.response.start":
            headers = MutableHeaders(scope=message)
            if _compressible(headers):
                headers.add_vary_header("Accept-Encoding")
        await send(message)

    return wrapped


class _Responder:
    def __init__(self, app: ASGIApp, enc: str, *, static: bool, minimum: int) -> None:
        self.app = app
        self.enc = enc
        self.static = static
        self.minimum = minimum

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        start: Message | None = None
        chunks: list[bytes] = []
        size = 0
        passing = False  # sending as it came: not compressible, or too big
        path: str = scope.get("path", "")

        async def wrapped(message: Message) -> None:
            nonlocal start, size, passing
            if passing:
                await send(message)
                return
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if not _compressible(headers):
                    passing = True
                    await send(message)
                    return
                headers.add_vary_header("Accept-Encoding")
                if message["status"] != 200 or "content-encoding" in headers:
                    passing = True
                    await send(message)
                    return
                start = message
                return
            if message["type"] != "http.response.body" or start is None:
                await send(message)
                return
            body = message.get("body", b"")
            chunks.append(body)
            size += len(body)
            if size > MAX_BODY:  # too big to hold: out as it came
                passing = True
                await send(start)
                await send(
                    {"type": "http.response.body", "body": b"".join(chunks), "more_body": True}
                )
                if not message.get("more_body", False):
                    await send({"type": "http.response.body", "body": b""})
                return
            if message.get("more_body", False):
                return
            await self._finish(start, b"".join(chunks), path, send)

        await self.app(scope, receive, wrapped)

    async def _finish(self, start: Message, body: bytes, path: str, send: Send) -> None:
        headers = MutableHeaders(scope=start)
        if len(body) < self.minimum:
            await send(start)
            await send({"type": "http.response.body", "body": body})
            return
        etag = headers.get("etag", "")
        key = (path, etag, self.enc)
        packed = STATIC_CACHE.get(key) if self.static and etag else None
        if packed is None:
            if len(body) > THREAD_OVER:
                packed = await anyio.to_thread.run_sync(
                    lambda: encode(body, self.enc, best=self.static)
                )
            else:
                packed = encode(body, self.enc, best=self.static)
            if self.static and etag:
                STATIC_CACHE.put(key, packed)
        headers["content-encoding"] = self.enc
        headers["content-length"] = str(len(packed))
        if etag and not etag.startswith("W/"):
            headers["etag"] = "W/" + etag
        await send(start)
        await send({"type": "http.response.body", "body": packed})
