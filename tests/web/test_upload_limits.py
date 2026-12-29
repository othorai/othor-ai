# SPDX-License-Identifier: Apache-2.0
"""0.61.17: how much anybody may send. A request over its page's limit is refused by its stated
size, or as soon as what has arrived passes the limit, before its form is read; the bigger limits
are for people who are signed in; and a company keeps so many files. Every refusal says so in
plain words, in place."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from typing import Any

import pytest
import sqlalchemy as sa

from othor.core.models import Company
from othor.core.tenancy import tenant_scope
from othor.setup import uploads
from othor.setup.models import Upload
from othor.web import body_limit
from tests.web.conftest import ROOT, Env, signup

MB = 1024 * 1024
HX = {"HX-Request": "true"}


def send(
    env: Env, url: str, body: bytes, *, headers: dict[str, str] | None = None, said: int | None = 0
) -> tuple[int, str, int]:
    """One POST straight to the app: (status, body, how many bytes the app took). `said`: the
    Content-Length (0: the real one; None: not said, as a chunked request)."""
    host, _, path = url.removeprefix("http://").partition("/")
    cookies = "; ".join(
        f"{c.name}={c.value}"
        for c in env.client.cookies.jar
        if host == c.domain.lstrip(".") or c.domain.lstrip(".") == host.split(":")[0]
    )
    hs = {"host": host, "cookie": cookies, **(headers or {})}
    if said is not None:
        hs["content-length"] = str(said or len(body))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/" + path,
        "raw_path": f"/{path}".encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(k.lower().encode(), v.encode()) for k, v in hs.items()],
        "client": ("127.0.0.1", 1),
        "server": (host, 80),
        "app": env.app,
    }
    step = 256 * 1024
    chunks = [body[i : i + step] for i in range(0, len(body), step)] or [b""]
    taken, out = 0, []

    async def receive() -> dict[str, Any]:
        nonlocal taken
        if not chunks:
            return {"type": "http.disconnect"}
        c = chunks.pop(0)
        taken += len(c)
        return {"type": "http.request", "body": c, "more_body": bool(chunks)}

    async def reply(m: Any) -> None:
        out.append(m)

    asyncio.run(env.app(scope, receive, reply))  # type: ignore[operator]
    status = next(m["status"] for m in out if m["type"] == "http.response.start")
    text = b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")
    return status, text.decode("utf-8", "replace"), taken


def form(size: int, name: str = "a.txt", field: str = "files", **more: str) -> tuple[bytes, str]:
    b = "x" * 12
    parts = "".join(
        f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
        for k, v in more.items()
    )
    head = (
        f'{parts}--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
        "Content-Type: text/plain\r\n\r\n"
    )
    return head.encode() + b"a" * size + f"\r\n--{b}--\r\n".encode(), (
        f"multipart/form-data; boundary={b}"
    )


@pytest.mark.parametrize(
    "path", ["/setup/upload/files", "/settings/logo", "/signup", "/look-back/new", "/nowhere"]
)
@pytest.mark.parametrize("said", [0, None])
def test_a_stranger_cannot_send_a_big_body(env: Env, path: str, said: int | None) -> None:
    body, kind = form(6 * MB)
    status, text, taken = send(env, ROOT + path, body, headers={"content-type": kind}, said=said)
    # by its stated size: nothing is read; without one: no further than the limit and a chunk
    if said is None and path in ("/look-back/new", "/nowhere"):
        assert status in (404, 413)  # no such page on the root host: not read at all
    else:
        assert status == 413 and "too large" in text.lower()
    assert taken == 0 if said == 0 else taken <= body_limit.DEFAULT + 512 * 1024


def test_a_wrong_size_does_not_help(env: Env) -> None:
    """A small stated size and a big body: counted as it comes."""
    body, kind = form(6 * MB)
    status, _t, taken = send(env, ROOT + "/signup", body, headers={"content-type": kind}, said=1000)
    assert status == 413 and taken <= body_limit.DEFAULT + 512 * 1024


def test_ordinary_posts_are_as_before(env: Env) -> None:
    signup(env)
    h = env.host("indigothread")
    tok = env.csrf(h + "/setup/upload")
    r = env.client.post(
        h + "/setup/upload/files",
        data={"csrf": tok},
        files=[("files", ("notes.txt", b"Net revenue is invoiced value less returns."))],
        headers=HX,
    )
    assert r.status_code == 200 and "notes.txt" in r.text
    # a file of several MB, from somebody signed in
    r = env.client.post(
        h + "/setup/upload/files",
        data={"csrf": tok},
        files=[("files", ("long.txt", b"a line of notes\n" * (5 * MB // 16)))],
        headers=HX,
    )
    assert r.status_code == 200 and "long.txt" in r.text


def test_past_the_limit_signed_in_says_so_in_place(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    signup(env)
    h = env.host("indigothread")
    tok = env.csrf(h + "/setup/upload")
    was = body_limit.ROUTES["/setup/upload/files"]
    monkeypatch.setitem(body_limit.ROUTES, "/setup/upload/files", (3 * MB, was[1]))
    body, kind = form(4 * MB, csrf=tok)
    heads = {"content-type": kind, "hx-request": "true"}
    status, text, _ = send(env, h + "/setup/upload/files", body, headers=heads)
    assert status == 413 and 'class="toast err"' in text
    assert "Too large to send at once. Add the files in smaller groups, each up to 25 MB." in text
    assert "Retry" not in text  # the same files would be refused again
    status, text, _ = send(env, h + "/setup/upload/files", body, headers=heads, said=None)
    assert status == 413 and 'class="toast err"' in text
    # without scripts: a page
    status, text, _ = send(env, h + "/setup/upload/files", body, headers={"content-type": kind})
    assert status == 413 and "<html" in text and "smaller groups" in text


def test_the_limits_fit_the_files_the_pages_allow() -> None:
    from othor.bm_document import flow
    from othor.core import logo

    room = 64 * 1024
    assert body_limit.ROUTES["/setup/upload/files"][0] >= 4 * uploads.MAX_BYTES
    assert body_limit.ROUTES["/setup/metrics/document"][0] >= uploads.MAX_BYTES + room
    assert body_limit.ROUTES["/look-back/new"][0] >= uploads.MAX_BYTES + room
    assert body_limit.ROUTES["/ontology/document"][0] >= flow.MAX_BYTES + room
    assert logo.MAX_BYTES + room <= body_limit.DEFAULT


# --- how much a company keeps --------------------------------------------------------------------


def _fill(env: Env, n: int, *, size: int = 1000, **kw: Any) -> uuid.UUID:
    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s:
        cid = s.scalars(sa.select(Company.id)).one()
    with svc.sf() as s, tenant_scope(cid):
        for i in range(n):
            sha = uuid.uuid4().hex * 2
            s.add(
                Upload(filename=f"f{i}.txt", kind="text", content_type="text/plain", size=size,
                       sha256=sha, storage_path=f"{sha}.bin", status="read", uploaded_by="t", **kw)
            )  # fmt: skip
        s.commit()
    return cid  # type: ignore[no-any-return]


def _drop(env: Env, name: str = "one.txt", n: int = 1) -> str:
    h = env.host("indigothread")
    tok = env.csrf(h + "/setup/upload")
    files = [("files", (f"{i}{name}", f"Net revenue {i} {name}".encode())) for i in range(n)]
    r = env.client.post(h + "/setup/upload/files", data={"csrf": tok}, files=files, headers=HX)
    assert r.status_code == 200
    return str(r.text)


def test_a_company_keeps_so_many_files(env: Env) -> None:
    signup(env)
    cid = _fill(env, uploads.MAX_FILES - 1)
    said = _drop(env, n=3)  # the first fits
    assert "This company has 300 files, the most it can keep." in said
    assert "Remove one you no longer need, then upload again." in said
    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s, tenant_scope(cid):
        assert s.scalar(sa.select(sa.func.count()).select_from(Upload)) == uploads.MAX_FILES


def test_a_company_keeps_so_much(env: Env) -> None:
    signup(env)
    _fill(env, 64, size=uploads.MAX_TOTAL // 64)
    assert "This company’s files have reached 2 GB, the most it can keep." in _drop(env)


def test_removing_makes_room_but_not_without_end(env: Env) -> None:
    """Files removed long ago don't count; adding and removing all day still ends."""
    signup(env)
    old = dt.datetime.now(dt.UTC) - dt.timedelta(days=3)
    _fill(env, uploads.MAX_FILES, deleted_at=old, created_at=old)
    assert "the most" not in _drop(env)
    _fill(env, uploads.MAX_FILES, deleted_at=dt.datetime.now(dt.UTC))
    assert "That’s a lot of files in one day. Upload the rest tomorrow." in _drop(env, "two.txt")


def test_the_same_file_again_is_not_one_more(env: Env) -> None:
    signup(env)
    _drop(env)
    _fill(env, uploads.MAX_FILES - 1)
    assert "the most" not in _drop(env)


def test_the_metrics_document_says_why(env: Env) -> None:
    from othor.web.routes import setup

    assert "most" in setup.DOC_ERRORS["full"] and "300" in setup.DOC_ERRORS["full"]
