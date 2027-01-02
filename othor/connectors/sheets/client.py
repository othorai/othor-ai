# SPDX-License-Identifier: Apache-2.0
"""Google Sheets access: the picked files only (Google Picker + `drive.file`, docs/05).

There is deliberately no call that lists or searches the user's Drive: the app sees exactly the
spreadsheets the owner picked. `FixtureSheetsClient` reads the local stand-in written by
`othor seed` (data/sample/sheets) and behaves like the API for tests and the demo.
"""

from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from othor.connectors.sheets.detect import MONTH_FIRST, col_letter, parse_date, slash_orders
from othor.core.http import outbound_client

DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
SCOPES = [DRIVE_FILE_SCOPE]  # never more (docs/05, docs/06 "Documents")
SHEETS_MIME = "application/vnd.google-apps.spreadsheet"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
DRIVE_API = "https://www.googleapis.com/drive/v3"


class TokenRevoked(RuntimeError):
    """Google access expired or was revoked: the source becomes disconnected (10m)."""


class AccessRemoved(RuntimeError):
    """This one picked file can no longer be read: "Access removed · Choose again"."""


class SheetsUnavailable(OSError):
    """Google didn't answer, or answered that it can't just now, each time it was asked (#557).
    An `OSError`, so a night marks the sheet stale and goes on without it."""


AGAIN = frozenset({429, 500, 502, 503, 504})  # "not now": the same request may work in a moment
WAITS = (1.0, 4.0)  # seconds before the second and the third try


def patient(
    send: Callable[[], httpx.Response], wait: Callable[[float], object] = time.sleep
) -> httpx.Response:
    """Google's answer to a request that is safe to send again, asked up to three times."""
    why, cause = "", None
    for pause in (0.0, *WAITS):
        if pause:
            wait(pause)
        try:
            r = send()
        except httpx.TransportError as e:  # a dropped connection, a timeout
            why, cause = "Google didn't answer", e
            continue
        if r.status_code not in AGAIN:
            return r
        why, cause = f"Google answered {r.status_code}", None
    raise SheetsUnavailable(why) from cause


@dataclass(frozen=True)
class FileMeta:
    id: str
    name: str
    modified: dt.datetime | None
    editor: str | None


class SheetsClient(Protocol):
    def account(self) -> str: ...
    def file_meta(self, file_id: str) -> FileMeta: ...
    def get(self, file_id: str) -> dict[str, Any]: ...


def _ts(v: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(v.replace("Z", "+00:00")) if v else None


class FixtureSheetsClient:
    """The stand-in. Revocation is read from auth.json (`revoked_at`); a removed file is one
    whose JSON is missing."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _auth(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((self.folder / "auth.json").read_text(encoding="utf-8"))
        return data

    def _check(self) -> None:
        if self._auth().get("revoked_at"):
            raise TokenRevoked("Google sign-in was revoked or the password changed")

    def account(self) -> str:
        self._check()
        return str(self._auth()["account"])

    def picker_files(self) -> list[FileMeta]:
        """Only the fixture Picker uses this: the files a Picker dialog would offer."""
        index = json.loads((self.folder / "index.json").read_text(encoding="utf-8"))
        return [self.file_meta(f["spreadsheetId"]) for f in index]

    def _doc(self, file_id: str) -> dict[str, Any]:
        self._check()
        p = self.folder / f"{file_id}.json"
        if "/" in file_id or not p.exists():
            raise AccessRemoved(file_id)
        data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        return data

    def file_meta(self, file_id: str) -> FileMeta:
        d = self._doc(file_id)
        drive = d.get("x_drive", {})
        return FileMeta(
            file_id,
            d["properties"]["title"],
            _ts(drive.get("modifiedTime")),
            (drive.get("lastModifyingUser") or {}).get("displayName"),
        )

    def get(self, file_id: str) -> dict[str, Any]:
        return self._doc(file_id)


_SERIAL_DAY_0 = dt.date(1899, 12, 30)  # what Google Sheets counts its dates from


def _a1(title: str) -> str:
    return "'" + title.replace("'", "''") + "'"


def unsettled_columns(values: list[list[Any]]) -> list[int]:
    """Columns whose slash dates could all be read either way ("1/1/2026", "2/1/2026", …)."""
    seen: dict[int, bool] = {}
    for row in values:
        for i, v in enumerate(row):
            if orders := slash_orders(str(v)):
                seen[i] = seen.get(i, True) and len(orders) == 2
    return [i for i, either in sorted(seen.items()) if either]


def month_first(shown: list[Any], held: list[Any]) -> bool:
    """Whether Google holds a column's dates month-first: the text shown against the day counts
    behind it. Only when every date that can tell says so."""
    said = set()
    for v, n in zip(shown, held, strict=False):
        if len(slash_orders(str(v))) != 2 or isinstance(n, bool) or not isinstance(n, int | float):
            continue
        day, month = parse_date(str(v), "dd/mm/yyyy"), parse_date(str(v), "mm/dd/yyyy")
        held_day = _SERIAL_DAY_0 + dt.timedelta(days=int(n))
        if day != month and held_day in (day, month):
            said.add(held_day == month)
    return said == {True}


class GoogleSheetsClient:
    """The real API with an access token for the `drive.file` scope."""

    def __init__(
        self,
        access_token: str,
        http: httpx.Client | None = None,
        wait: Callable[[float], object] = time.sleep,
    ) -> None:
        self._token = access_token
        self._wait = wait
        self._http = http or outbound_client()

    def _get(self, url: str, params: Any = None) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._token}"}
        r = patient(lambda: self._http.get(url, params=params, headers=headers), self._wait)
        if r.status_code == 401:
            raise TokenRevoked("Google access expired or was revoked")
        if r.status_code in (403, 404):
            raise AccessRemoved(url)
        r.raise_for_status()
        data: dict[str, Any] = r.json()
        return data

    def account(self) -> str:
        # about.get works under drive.file: no email or profile scope needed
        d = self._get(f"{DRIVE_API}/about", {"fields": "user(emailAddress)"})
        return str(d["user"]["emailAddress"])

    def file_meta(self, file_id: str) -> FileMeta:
        d = self._get(
            f"{DRIVE_API}/files/{quote(file_id, safe='')}",
            {"fields": "id,name,mimeType,modifiedTime,lastModifyingUser(displayName)"},
        )
        if d.get("mimeType") != SHEETS_MIME:
            raise AccessRemoved(file_id)  # only Google Sheets are ever read
        return FileMeta(
            file_id,
            d["name"],
            _ts(d.get("modifiedTime")),
            (d.get("lastModifyingUser") or {}).get("displayName"),
        )

    def _settle_slash_dates(self, file_id: str, sheets: list[dict[str, Any]]) -> None:
        """ "2/1/2026" is 1 February in a US sheet and 2 January in an Indian one, and the text
        alone can't say. Only for columns where no date settles it, ask Google for the day it
        holds (#310); the sheet's locale isn't enough, as a column can have its own format."""
        asked = [(tab, i) for tab in sheets for i in unsettled_columns(tab.get("values", []))]
        if not asked:
            return
        cols = [(tab, i, col_letter(i)) for tab, i in asked]
        got = self._get(
            f"{SHEETS_API}/{quote(file_id, safe='')}/values:batchGet",
            [("ranges", f"{_a1(tab['properties']['title'])}!{c}:{c}") for tab, _, c in cols]
            + [
                ("valueRenderOption", "UNFORMATTED_VALUE"),
                ("dateTimeRenderOption", "SERIAL_NUMBER"),
                ("majorDimension", "COLUMNS"),
            ],
        )
        for (tab, i, _), vr in zip(cols, got.get("valueRanges", []), strict=False):
            held = (vr.get("values") or [[]])[0]
            if month_first([r[i] if i < len(r) else "" for r in tab["values"]], held):
                tab.setdefault(MONTH_FIRST, []).append(i)

    def get(self, file_id: str) -> dict[str, Any]:
        """Same shape as the stand-in: properties, merges and formatted values per sheet."""
        doc = self._get(
            f"{SHEETS_API}/{quote(file_id, safe='')}",
            {"fields": "spreadsheetId,properties(title,locale,timeZone),sheets(properties,merges)"},
        )
        titles = [s["properties"]["title"] for s in doc.get("sheets", [])]
        if titles:
            vals = self._get(
                f"{SHEETS_API}/{quote(file_id, safe='')}/values:batchGet",
                [("ranges", _a1(t)) for t in titles]
                + [("valueRenderOption", "FORMATTED_VALUE"), ("majorDimension", "ROWS")],
            )
            for sheet, vr in zip(doc["sheets"], vals.get("valueRanges", []), strict=False):
                sheet["values"] = vr.get("values", [])
            self._settle_slash_dates(file_id, doc["sheets"])
        meta = self.file_meta(file_id)
        doc["x_drive"] = {
            "modifiedTime": meta.modified.isoformat() if meta.modified else None,
            "lastModifyingUser": {"displayName": meta.editor},
        }
        return doc
