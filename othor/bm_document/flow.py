# SPDX-License-Identifier: Apache-2.0
"""Upload, Apply, Undo, Discard and the 7-day keep (U1, U5, U6).

- `upload`: the file checked on the server (kind, 5 MB, zip caps), stored encrypted with the
  company in the AAD, read by code (then the model for the rest), and kept as a `bm_import` with
  its change list for 7 days. Events carry ids, counts and the hash, never the content.
- `apply`: re-checked against the current version (redrafted if the Business Model moved), then
  **one** Business Model version with every ticked record change, and in the same transaction the
  watches started or stopped, the questions answered and the suggestions accepted or declined.
- `undo`: the version undone (a new version), its watches put back, its questions and suggestions
  open again.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import uuid
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.bm_document import read as rd
from othor.bm_document import split as sp
from othor.core.config import Settings
from othor.core.events import record_event
from othor.core.models import Company
from othor.ontology import service
from othor.ontology.models import BmImport, OntologyVersion

MAX_BYTES = 5 * 1024 * 1024
KEEP = dt.timedelta(days=7)
KINDS = {"docx": "docx", "md": "md", "txt": "text", "pdf": "pdf"}
ACCEPT = ".docx,.pdf,.md,.txt"


class Refused(ValueError):
    """An upload Othor AI won't read: `code` picks the panel's words."""

    def __init__(self, code: str, n: int = 0) -> None:
        super().__init__(code)
        self.code, self.n = code, n


class Redrafted(ValueError):
    """The Business Model changed after the list was drafted; the list was drafted again."""


def _aad(company_id: uuid.UUID, sha: str) -> bytes:
    return f"bm_document:{company_id}:{sha}".encode()


def _folder(settings: Settings, company_id: uuid.UUID) -> Path:
    return settings.uploads_dir(company_id) / "bm_document"


def check(name: str, data: bytes) -> str:
    """The file's kind, or Refused: a kind Othor AI reads here, the content that kind (zip parts,
    `%PDF`, UTF-8), within 5 MB and the zip caps. XLSX, CSV and images aren't read here."""
    from othor.setup import filecheck
    from othor.setup.uploads import UploadRefused

    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if not data:
        raise Refused("empty")
    if len(data) > MAX_BYTES:
        raise Refused("too_big")
    if ext not in KINDS:
        raise Refused("kind")
    try:
        filecheck.check(name, data)
    except UploadRefused as e:
        raise Refused("too_big" if str(e) == filecheck.TOO_LARGE else "mismatch") from e
    return KINDS[ext]


def store(settings: Settings, key: Any, company_id: uuid.UUID, data: bytes) -> tuple[str, str]:
    sha = hashlib.sha256(data).hexdigest()
    folder = _folder(settings, company_id)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{sha}.bin"
    (folder / name).write_bytes(key.encrypt(data, aad=_aad(company_id, sha)))
    return sha, name


def read_file(settings: Settings, key: Any, imp: BmImport) -> bytes:
    raw = (_folder(settings, imp.company_id) / str(imp.storage_path)).read_bytes()
    return bytes(key.decrypt(raw, aad=_aad(imp.company_id, imp.file_sha256)))


def _drop_file(s: Session, settings: Settings, imp: BmImport) -> None:
    """The file goes (the list stays for its days); another import of the same file keeps it."""
    if not imp.storage_path:
        return
    others = s.scalar(
        sa.select(sa.func.count())
        .select_from(BmImport)
        .where(BmImport.storage_path == imp.storage_path, BmImport.id != imp.id)
    )
    if not others:
        (_folder(settings, imp.company_id) / imp.storage_path).unlink(missing_ok=True)
    imp.storage_path = None


def upload(
    s: Session,
    settings: Settings,
    key: Any,
    company: Company,
    *,
    filename: str,
    data: bytes,
    actor: str,
    now: dt.datetime,
    today: dt.date,
    gateway: Any = None,
    preview: Any = None,
) -> BmImport:
    """Check, store and read one uploaded document (inside the tenant scope). Refused before
    anything is stored when the file isn't one Othor AI reads; a stored one that can't be read
    (a scan) is kept as a failed import and refused."""
    name = sp.norm(Path(filename).name)[:300] or "document"
    kind = check(name, data)
    sha, path = store(settings, key, company.id, data)
    imp = BmImport(
        file_name=name,
        file_sha256=sha,
        file_size=len(data),
        file_kind=kind,
        storage_path=path,
        status="reading",
        version_at=service.current_number(s),
        rows={},
        created_by=actor,
        expires_at=now + KEEP,
    )
    s.add(imp)
    s.flush()
    try:
        text, ident = sp.text_of(kind, data)
    except sp.Unreadable as e:
        return _failed(s, imp, actor, "scan" if str(e) == "scan" else "unreadable")
    except Exception:  # a damaged file: never its content in a log
        return _failed(s, imp, actor, "unreadable")
    split = sp.split(text, ident)
    export = rd.find_export(s, split.doc_id)
    imp.export_id, imp.doc_id = (export.id, export.doc_id) if export else (None, None)
    record_event(
        s,
        actor=actor,
        action="ontology.document_uploaded",
        object_type="bm_import",
        object_id=imp.id,
        after={
            "file": name,
            "sha256": sha,
            "size": len(data),
            "kind": kind,
            "export": export.doc_id if export else None,
        },
    )
    try:
        got = rd.draft(s, settings, company, split, today, gateway=gateway, preview=preview)
    except rd.TooMany as e:
        _failed(s, imp, actor, "too_many", e.n)
        raise Refused("too_many", e.n) from e
    imp.rows, imp.status = got, "ready"
    _read_event(s, imp, actor)
    return imp


def _read_event(s: Session, imp: BmImport, actor: str) -> None:
    rows = imp.rows.get("rows") or []
    by: dict[str, int] = {}
    for r in rows:
        by[r["kind"]] = by.get(r["kind"], 0) + 1
    model = (imp.rows.get("notes") or {}).get("model")
    from othor.bm_document.model_read import PROMPT

    record_event(
        s,
        actor=actor,  # Othor AI's read, asked by the uploader (the Audit log's AI_MADE)
        action="ontology.document_read",
        object_type="bm_import",
        object_id=imp.id,
        after={
            "rows": by,
            "model": bool(model),
            "prompt": f"{PROMPT[0]} {PROMPT[1]}" if model else None,
        },
    )


def _failed(s: Session, imp: BmImport, actor: str, code: str, n: int = 0) -> BmImport:
    imp.status, imp.rows = "failed", {"error": code, "n": n}
    record_event(
        s,
        actor=actor,
        action="ontology.document_uploaded",
        object_type="bm_import",
        object_id=imp.id,
        after={
            "file": imp.file_name,
            "sha256": imp.file_sha256,
            "size": imp.file_size,
            "kind": imp.file_kind,
            "refused": code,
        },
    )
    if code != "too_many":
        raise Refused(code)
    return imp


def get(s: Session, import_id: str) -> BmImport | None:
    """An import of this company (the tenant scope), not deleted; another company's is None."""
    try:
        iid = uuid.UUID(import_id)
    except ValueError:
        return None
    return s.scalars(
        sa.select(BmImport).where(BmImport.id == iid, BmImport.deleted_at.is_(None))
    ).first()


def waiting(s: Session, now: dt.datetime) -> BmImport | None:
    """The latest list still waiting for Apply (within its 7 days)."""
    return s.scalars(
        sa.select(BmImport)
        .where(BmImport.status == "ready", BmImport.expires_at > now, BmImport.deleted_at.is_(None))
        .order_by(BmImport.created_at.desc())
    ).first()


# --- Apply ---------------------------------------------------------------------------------------


def _merged(
    s: Session, rows: list[dict[str, Any]]
) -> tuple[list[Any], dict[tuple[str, str], dict[str, Any] | None]]:
    """The ticked rows' record changes as one list (one change per record): each row's fields
    over the record as it is now, a retire winning; numbers moved between owners last."""
    live = {(r.type, r.key): dict(r.body or {}) for r in service.active(s)}
    final: dict[tuple[str, str], dict[str, Any] | None] = {}
    areas: dict[str, dict[str, list[str]]] = {}
    for row in rows:
        for c in row["act"].get("changes") or []:
            k = (c["type"], c["key"])
            if c["op"] == "retire":
                final[k] = None
                continue
            if k in final and final[k] is None:
                continue
            base = final.get(k) or dict(live.get(k) or {})
            was = live.get(k) or {}
            diff = {f: v for f, v in c["body"].items() if was.get(f) != v}
            gone = [f for f in was if f not in c["body"]]
            new = {**base, **diff}
            for f in gone:
                new.pop(f, None)
            final[k] = new
        for owner, d in (row["act"].get("areas") or {}).items():
            a = areas.setdefault(owner, {"add": [], "remove": []})
            a["add"] += d.get("add") or []
            a["remove"] += d.get("remove") or []
    for owner, d in areas.items():
        k = ("owner", owner)
        if k in final and final[k] is None:
            continue
        body = final.get(k) or dict(live.get(k) or {})
        if not body:
            continue
        have = [x for x in body.get("areas") or [] if x not in d["remove"]]
        have += [x for x in d["add"] if x not in have]
        final[k] = {**body, "areas": have}
    changes = [
        service.retire(t, k) if b is None else service.put(t, k, b)
        for (t, k), b in sorted(final.items())
    ]
    return changes, final


def apply(
    s: Session,
    settings: Settings,
    key: Any,
    company: Company,
    imp: BmImport,
    ticked: set[str],
    *,
    actor: str,
    now: dt.datetime,
    today: dt.date,
) -> OntologyVersion | None:
    """One version from the ticked rows (inside the tenant scope); the caller compiles and
    commits. Redrafted when the Business Model moved since the list was drafted."""
    from othor.engine import watches as wt
    from othor.engine.holds import stop_watch
    from othor.engine.models import Proposal
    from othor.engine.proposals import _changes
    from othor.home import answers
    from othor.ontology.models import Question

    if imp.status != "ready":
        raise ValueError("not ready")
    if service.current_number(s) != imp.version_at and imp.storage_path:
        redraft(s, settings, key, company, imp, today)
        raise Redrafted()
    rows = [r for r in imp.rows.get("rows") or [] if r["id"] in ticked and r["kind"] != "chat"]
    # #178: a goal's new name follows its new target: applied only with the target's own row
    led = {r["ref"] for r in rows if r["kind"] != "rename"}
    rows = [r for r in rows if r["kind"] != "rename" or r["act"].get("follows") in led]
    changes, _final = _merged(s, rows)
    props: list[tuple[Proposal, bool]] = []
    qs: list[tuple[Question, str, list[Any]]] = []
    seen = {(c.type, c.key) for c in changes}
    for r in rows:
        if r["act"].get("proposal"):
            pa = r["act"]["proposal"]
            p = s.scalars(sa.select(Proposal).where(Proposal.id == uuid.UUID(pa["id"]))).first()
            if p is None or p.status != "open":
                continue
            if pa["accept"]:
                for c in _changes(s, p):
                    if (c.type, c.key) not in seen:
                        changes.append(c)
                        seen.add((c.type, c.key))
            props.append((p, bool(pa["accept"])))
        if r["act"].get("question"):
            qa = r["act"]["question"]
            q = s.scalars(sa.select(Question).where(Question.id == uuid.UUID(qa["id"]))).first()
            if q is None or q.status == "answered":
                continue
            got, _out, said = answers.changes_for_reply(s, q, qa["choice"], today)
            got = [c for c in got if (c.type, c.key) not in seen]
            seen |= {(c.type, c.key) for c in got}
            changes += got
            qs.append((q, said, got))
    before = service.current_number(s)
    v = service.apply(
        s,
        changes,
        actor=actor,
        reason=f"From your document {imp.file_name}"[:300],
        source_ref={
            "from": f"Your document · {imp.file_name}"[:200],
            "document": imp.file_sha256,
            "export": imp.doc_id,
            "import": str(imp.id),
        },
    )
    n = v.number if v is not None else None
    started, stopped = [], []
    for r in rows:
        for wid in r["act"].get("watch_stop") or []:
            w = stop_watch(s, uuid.UUID(wid), actor=actor, now=now)
            if w is not None:
                stopped.append(wid)
        for ws in r["act"].get("watch_start") or []:
            w = wt.create(
                s,
                label=str(ws["label"])[:200],
                indicator=dict(ws["indicator"]),
                threshold=str(ws["threshold"]),
                direction=str(ws["direction"]),
                owner_name=str(ws.get("owner") or "")[:120],
                since=today,
                actor=actor,
            )
            started.append(str(w.id))
    for q, said, _got in qs:
        q.status, q.answered_at, q.answer_text = "answered", now, said[:500]
        q.answer_version, q.skipped_until = n, None
        record_event(
            s,
            actor=actor,
            action="question.answered",
            object_type="question",
            object_id=q.id,
            before={"status": "open"},
            after={"answer": said[:200], "version": n, "from": "document"},
        )
    for p, accept in props:
        p.status = "accepted" if accept else "declined"
        p.decided_at, p.decided_by, p.undone_at = now, actor, None
        p.applied_version = n if accept else None
        record_event(
            s,
            actor=actor,
            action="proposal.accepted" if accept else "proposal.declined",
            object_type="proposal",
            object_id=p.id,
            before={"status": "open"},
            after={
                "status": p.status,
                "kind": p.kind,
                "version": p.applied_version,
                "from": "document",
            },
        )
    all_rows = imp.rows.get("rows") or []
    imp.status, imp.version_applied = "applied", n
    imp.applied = {
        "watches_started": started,
        "watches_stopped": stopped,
        "questions": [str(q.id) for q, _s, _g in qs],
        "proposals": [str(p.id) for p, _a in props],
        "ticked": [r["id"] for r in rows],
    }
    record_event(
        s,
        actor=actor,
        action="ontology.document_applied",
        object_type="ontology_version" if v is not None else "bm_import",
        object_id=v.id if v is not None else imp.id,
        before={"version": before},
        after={
            "version": n,
            "file": imp.file_name,
            "import": str(imp.id),
            "ticked": len(rows),
            "unticked": len([r for r in all_rows if r["kind"] != "chat"]) - len(rows),
            "watches": len(started) + len(stopped),
            "answers": len(qs) + len(props),
        },
    )
    return v


def applied_count(imp: BmImport) -> int:
    return len((imp.applied or {}).get("ticked") or [])


def redraft(
    s: Session, settings: Settings, key: Any, company: Company, imp: BmImport, today: dt.date
) -> None:
    """The list drafted again on the Business Model as it is now (code only: the model's rows
    are kept as they were, since the document's words haven't changed)."""
    data = read_file(settings, key, imp)
    text, ident = sp.text_of(imp.file_kind, data)
    old_model = [r for r in imp.rows.get("rows") or [] if r.get("quote") and r["kind"] != "chat"]
    got = rd.draft(s, settings, company, sp.split(text, ident), today)
    got["rows"] = (
        [r for r in got["rows"] if r["kind"] != "chat"]
        + old_model
        + [r for r in got["rows"] if r["kind"] == "chat"]
    )
    for i, r in enumerate(got["rows"], 1):
        r["id"] = f"r{i}"
    got.setdefault("notes", {})["redrafted"] = True
    imp.rows, imp.version_at = got, service.current_number(s)


# --- Undo, Discard, the 7 days -------------------------------------------------------------------


def undo(s: Session, imp: BmImport, *, actor: str, now: dt.datetime) -> OntologyVersion | None:
    from othor.engine import watches as wt
    from othor.engine.holds import stop_watch
    from othor.engine.models import Proposal, Watch
    from othor.ontology.models import Question

    if imp.status != "applied":
        raise ValueError("not applied")
    done = imp.applied or {}
    nv = None
    if imp.version_applied is not None:
        nv = service.undo(s, imp.version_applied, actor=actor, extra={"import": str(imp.id)})
    for wid in done.get("watches_started") or []:
        stop_watch(s, uuid.UUID(wid), actor=actor, now=now)
    for wid in done.get("watches_stopped") or []:
        w = s.scalars(sa.select(Watch).where(Watch.id == uuid.UUID(wid))).first()
        if w is not None:
            wt.create(
                s,
                label=w.label,
                indicator=dict(w.indicator or {}),
                threshold=w.threshold,
                direction=w.direction,
                owner_name=w.owner_name,
                since=w.since,
                actor=actor,
                from_finding=w.created_from_finding,
            )
    for qid in done.get("questions") or []:
        q = s.scalars(sa.select(Question).where(Question.id == uuid.UUID(qid))).first()
        if q is not None and q.status == "answered":
            q.status, q.answered_at, q.answer_text = "open", None, None
            q.answer_version, q.answer_record_id = None, None
            record_event(
                s,
                actor=actor,
                action="question.undone",
                object_type="question",
                object_id=q.id,
                before={"status": "answered"},
                after={"status": "open", "import": str(imp.id)},
            )
    for pid in done.get("proposals") or []:
        p = s.scalars(sa.select(Proposal).where(Proposal.id == uuid.UUID(pid))).first()
        if p is not None and p.status in ("accepted", "declined"):
            was = p.status
            p.status, p.decided_at, p.decided_by, p.applied_version = "open", None, None, None
            p.undone_at = now
            record_event(
                s,
                actor=actor,
                action="proposal.undone",
                object_type="proposal",
                object_id=p.id,
                before={"status": was},
                after={"status": "open", "import": str(imp.id)},
            )
    imp.status = "undone"
    imp.applied = {**done, "undone_version": nv.number if nv is not None else None}
    return nv


def discard(s: Session, settings: Settings, imp: BmImport, *, actor: str) -> None:
    n = len(imp.rows.get("rows") or [])
    imp.status = "discarded"
    _drop_file(s, settings, imp)
    record_event(
        s,
        actor=actor,
        action="ontology.document_discarded",
        object_type="bm_import",
        object_id=imp.id,
        before={"rows": n},
    )


def expire_all(sf: sessionmaker[Session], settings: Settings, now: dt.datetime) -> int:
    """The worker's minute tick: past their 7 days, a list that wasn't applied is expired and its
    file deleted; an applied one keeps its file as that version's source."""
    from othor.core.tenancy import system_scope

    n = 0
    with sf() as s, system_scope("bm_document: the 7-day keep"):
        rows = s.scalars(
            sa.select(BmImport).where(
                BmImport.expires_at <= now,
                BmImport.status != "applied",
                BmImport.storage_path.is_not(None),
            )
        ).all()
        for imp in rows:
            (_folder(settings, imp.company_id) / str(imp.storage_path)).unlink(missing_ok=True)
            imp.storage_path = None
            if imp.status in ("ready", "reading"):
                imp.status = "expired"
            n += 1
        s.commit()
    return n
