# SPDX-License-Identifier: Apache-2.0
"""0.61.17: choosing a file that is too large says so in place at once: nothing is sent, and the
page stays as it was. A file that fits goes up as before."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.ui.test_in_place import browser  # noqa: F401
from tests.web.conftest import BASE

pytestmark = pytest.mark.browser


def test_a_file_too_large_is_said_before_it_is_sent(
    browser: Any,  # noqa: F811
    live: tuple[int, str],
    tmp_path: Path,
) -> None:
    expect = pytest.importorskip("playwright.sync_api").expect
    port, session = live
    host = f"indigothread.{BASE}"
    ctx = browser.new_context()
    ctx.add_cookies([{"name": "othor_session", "value": session, "domain": host, "path": "/"}])
    page = ctx.new_page()
    errors, posts = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
    page.goto(f"http://{host}:{port}/setup/upload", wait_until="networkidle")
    box = page.locator('input[type="file"][name="files"]')

    big = tmp_path / "ledger.txt"
    big.write_bytes(b"a" * (26 * 1024 * 1024))
    box.set_input_files(str(big))
    toast = page.locator("#toast-dock .toast")
    expect(toast).to_have_text("“ledger.txt” is too large. Files up to 25 MB.")
    many = []
    for i in range(5):
        f = tmp_path / f"part{i}.txt"
        f.write_bytes(b"a" * (21 * 1024 * 1024))
        many.append(str(f))
    box.set_input_files(many)
    expect(toast).to_have_text(
        "Too large to send at once. Add the files in smaller groups, up to 100 MB together."
    )
    assert posts == []

    small = tmp_path / "notes.txt"
    small.write_text("Net revenue is invoiced value less returns.")
    with page.expect_response(lambda r: r.url.endswith("/setup/upload/files")) as got:
        box.set_input_files(str(small))
    assert got.value.status == 200
    expect(page.locator("#files")).to_contain_text("notes.txt")
    assert errors == []
