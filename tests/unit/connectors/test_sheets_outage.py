# SPDX-License-Identifier: Apache-2.0
"""A short Google outage (#557): the client asks again, and an outage that lasts is a source that
couldn't be read, never a failed night."""

from __future__ import annotations

import httpx
import pytest

from othor.connectors.sheets.client import (
    WAITS,
    AccessRemoved,
    GoogleSheetsClient,
    SheetsUnavailable,
    TokenRevoked,
)
from othor.engine import reasons
from othor.engine.orchestrator import SourceOutcome, _soft

OK = {"user": {"emailAddress": "owner@indigothread.example"}}


def _client(*answers: int | Exception) -> tuple[GoogleSheetsClient, list[int], list[float]]:
    """A client whose Google gives these answers in turn; the last one again after that."""
    asked: list[int] = []
    waited: list[float] = []

    def reply(_: httpx.Request) -> httpx.Response:
        a = answers[min(len(asked), len(answers) - 1)]
        asked.append(1)
        if isinstance(a, Exception):
            raise a
        return httpx.Response(a, json=OK if a == 200 else {})

    http = httpx.Client(transport=httpx.MockTransport(reply))
    return GoogleSheetsClient("t", http, wait=waited.append), asked, waited


@pytest.mark.parametrize("first", [429, 500, 503, httpx.ConnectError("x"), httpx.ReadTimeout("x")])
def test_a_short_outage_is_asked_again(first: int | Exception) -> None:
    client, asked, waited = _client(first, 200)
    assert client.account() == "owner@indigothread.example"
    assert len(asked) == 2 and waited == [WAITS[0]]


@pytest.mark.parametrize("always", [503, httpx.ConnectError("x")])
def test_an_outage_that_lasts_is_a_stale_source(always: int | Exception) -> None:
    client, asked, waited = _client(always)

    def read() -> SourceOutcome:
        client.account()
        return SourceOutcome(True, {})

    out = _soft(read)  # as the night reads a source: no exception, so the run goes on
    assert not out.ok
    assert out.detail == {"reason": reasons.NO_ANSWER, "error": "SheetsUnavailable"}
    assert len(asked) == 3 and waited == list(WAITS)


@pytest.mark.parametrize(
    ("status", "error"), [(401, TokenRevoked), (403, AccessRemoved), (404, AccessRemoved)]
)
def test_a_refusal_is_not_asked_again(status: int, error: type[Exception]) -> None:
    client, asked, waited = _client(status)
    with pytest.raises(error):
        client.account()
    assert len(asked) == 1 and not waited


def test_a_refresh_that_google_cannot_answer_is_an_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    """It was read as access revoked, and the source was disconnected."""
    from othor.connectors.sheets import client as c
    from othor.connectors.sheets import oauth
    from othor.connectors.sheets.access import client_for
    from othor.core.config import Settings

    monkeypatch.setattr(c, "WAITS", ())
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    with pytest.raises(SheetsUnavailable):
        oauth.refresh(Settings(_env_file=None, env="test"), "r", http)  # type: ignore[call-arg]
    monkeypatch.setattr(oauth, "outbound_client", lambda: http)
    secret = {"refresh_token": "r", "access_token": "a", "expires_at": "2026-01-01T00:00:00+00:00"}
    settings = Settings(_env_file=None, env="test", sheets_mode="google")  # type: ignore[call-arg]
    with pytest.raises(SheetsUnavailable):
        client_for(settings, secret)
