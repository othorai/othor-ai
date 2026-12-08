# SPDX-License-Identifier: Apache-2.0
"""An uploaded Business Model document → one list of changes (U2, U4). Code first, always:

1. Which export? The document id is looked up in `bm_export` for this company only; not found,
   it's "a document of your own" (matched by name).
2. Split into entries (`split`), each compared field by field with what was exported; a changed
   field is read by its own reader (`fields`); one code can't read waits for the model or the chat.
3. An exported entry that's gone is a Remove row; a whole section gone is one unticked row
   ("left as they are"); removing a number something else reads is a Check row, unticked.
4. Answers on S and Q lines: yes / no and a question's quick replies by code.
5. Conflicts are named: changed on the page since the document was made (the newer page value
   kept, the row unticked), a goal on a number the same document removes, a change that can't be
   computed.

Every before and after, and every effect, is computed by code from the records, the spec
compiled in memory and the run's stored results. The model's own words and numbers are never
shown (`model_read` turns its drafts into rows whose lines are code's).
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.bm_document import fields as fx
from othor.bm_document.build import ANSWER, NUMBER_OF, TITLE_OF, Doc, Entry, build
from othor.bm_document.split import Split, Written, norm
from othor.core import fmt
from othor.core.config import Settings
from othor.core.models import Company
from othor.core.numbers import N
from othor.ontology import service
from othor.ontology.models import BmExport, BmRef

MAX_ROWS = 200
REMOVABLE = {
    "business_fact",
    "goal",
    "metric",
    "breakdown",
    "rule",
    "owner",
    "known_pattern",
    "vocabulary",
    "alias",
    "customer",
    "competitor",
    "watch",
}
SECTION_REMOVABLE = "GNDROPWT"
GROUPS: tuple[tuple[str, str], ...] = (
    ("B", "The business"),
    ("G", "Goals"),
    ("NDR", "Numbers"),
    ("OPW", "Owners, patterns and words"),
    ("T", "Watches"),
    ("SQ", "Suggestions and questions"),
)
BADGES = {
    "change": "Change",
    "add": "Add",
    "remove": "Remove",
    "answer": "Answer",
    "accept": "Accept",
    "decline": "Decline",
    "check": "Check",
    "chat": "For the chat",
    "rename": "Change",  # #178: a goal's name following its new target, its own tick
}
FOR_CHAT = "Not a change I can make from the document"
CANT_COMPUTE = "That change can’t be computed"


class TooMany(ValueError):
    def __init__(self, n: int) -> None:
        super().__init__(n)
        self.n = n


def group_of(ref_or_prefix: str) -> str:
    p = ref_or_prefix[:1]
    return next(t for ps, t in GROUPS if p in ps)


def _row(
    kind: str,
    ref: str | None,
    title: str,
    prefix: str,
    *,
    diffs: list[dict[str, str]] | None = None,
    lines: list[str] | None = None,
    quote: str | None = None,
    conflict: str | None = None,
    ticked: bool = True,
    act: dict[str, Any] | None = None,
    chat: str | None = None,
    after: str | None = None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "badge": BADGES[kind],
        "ref": ref or "",
        "title": title,
        "prefix": prefix,
        "group": group_of(prefix),
        "diffs": diffs or [],
        "after": after,
        "lines": lines or [],
        "quote": quote,
        "conflict": conflict,
        "ticked": ticked and kind != "chat",
        "act": act or {},
        "chat": chat,
    }


def find_export(s: Session, doc_id: str | None) -> BmExport | None:
    """The export a document id names, in this company only (the tenant scope); an id from
    another company is never matched."""
    if not doc_id:
        return None
    return s.scalars(
        sa.select(BmExport).where(BmExport.doc_id == doc_id).order_by(BmExport.created_at.desc())
    ).first()


def _records(s: Session) -> dict[tuple[str, str], dict[str, Any]]:
    return {(r.type, r.key): dict(r.body or {}) for r in service.active(s)}


def _refs(s: Session) -> dict[str, tuple[str, str]]:
    return {r.ref: (r.type, r.key) for r in s.scalars(sa.select(BmRef))}


# --- one entry's fields → its change -------------------------------------------------------------


class Pending:
    """One entry's reading: the body it ends with, the moves of a number between owners, the
    watches stopped and started, and what code couldn't read."""

    def __init__(self, type_: str, key: str, body: dict[str, Any] | None) -> None:
        self.type, self.key = type_, key
        self.body = dict(body) if body is not None else None
        self.extra: list[dict[str, Any]] = []  # other records changed with it (a code map)
        self.areas: dict[str, dict[str, list[str]]] = {}
        self.watch: dict[str, Any] = {}
        self.unread: dict[str, str] = {}


def read_field(p: Pending, label: str, value: str, ctx: fx.Ctx) -> None:
    """Apply one changed field onto `p`; CantRead when code can't."""
    if p.body is None and p.type != "watch":
        p.body = {}
    t, b = p.type, p.body if p.body is not None else {}
    v = norm(value)
    if t == "business_fact" and label == "Text":
        b["text"] = v
    elif t == "materiality" and label == "Over":
        from othor.bm_document.build import money_amount

        try:
            b.update({"amount": f"{money_amount(v):f}", "source": "owner"})
        except ValueError as e:
            raise fx.CantRead("floor") from e
    elif t == "goal":
        unit = ctx.records.get(("metric", str(b.get("metric"))), {}).get("unit")
        if label == "Name":
            b["name"] = v
        elif label == "Number":
            k = ctx.find("metric", v)
            if k is None:
                raise fx.CantRead("number")
            b["metric"] = k
        elif label == "Target":
            b.update(fx.parse_target(v, unit, b))
        elif label == "By":
            b["by"] = fx.parse_date(v).isoformat()
        else:
            raise fx.CantRead(label)
    elif t == "metric":
        if label == "Name":
            b["name"] = v
        elif label == "Means":
            b["description"] = v
        elif label == "Worked out as":
            if not b.get("formula"):
                raise fx.CantRead("a part's definition")
            b["formula"] = fx.parse_formula(v, ctx, b["formula"])
        elif label == "Unit":
            b.update(fx.parse_unit(v, b))
        elif label == "Good when":
            p.body = b = fx.parse_good(v, b, ctx.today)
        elif label == "Broken down by":
            b["breakdowns"] = fx.parse_breakdowns(v, ctx)
        elif label == "Area":
            from othor.ontology import areas

            try:
                area = areas.clean(v)
            except ValueError as e:
                raise fx.CantRead("area") from e
            b.pop("area", None)
            if area:
                b["area"] = area
        elif label == "At the top of briefs":
            kind = fx.answer_kind(v)
            if kind is None:
                raise fx.CantRead("headline")
            b["headline"] = kind == "yes"
        elif label == "Owner":
            new = (
                None
                if norm(v).casefold() in ("no one yet", "no one", "—", "")
                else (ctx.find("owner", v))
            )
            if new is None and norm(v).casefold() not in ("no one yet", "no one", "—", ""):
                raise fx.CantRead("owner")
            for ok, ob in ((k, x) for (tt, k), x in ctx.records.items() if tt == "owner"):
                if p.key in (ob.get("areas") or []) and ok != new:
                    p.areas.setdefault(ok, {"add": [], "remove": []})["remove"].append(p.key)
            if new is not None:
                p.areas.setdefault(new, {"add": [], "remove": []})["add"].append(p.key)
        else:
            raise fx.CantRead(label)
    elif t == "breakdown":
        if label == "Name":
            b["name"] = v
        elif label == "Code map" and b.get("vocabulary"):
            vk = str(b["vocabulary"])
            vb = dict(ctx.records.get(("vocabulary", vk)) or {})
            if not vb:
                raise fx.CantRead("code map")
            vb["entries"] = fx.parse_code_map(v)
            p.extra.append({"op": "put", "type": "vocabulary", "key": vk, "body": vb})
        else:
            raise fx.CantRead(label)
    elif t == "owner":
        if label == "Name":
            b["name"] = v
        elif label == "Role":
            b["role"] = "" if v in ("—", "-") else v
        elif label == "Owns":
            b["areas"] = fx.parse_owns(v, ctx)
        else:
            raise fx.CantRead(label)
    elif t == "known_pattern":
        if label == "Name":
            b["name"] = v
        elif label == "When":
            b["window"] = fx.parse_window(v, dict(b.get("window") or {}))
        elif label == "Numbers it covers":
            b["metrics"] = fx.parse_metrics(v, ctx)
        else:
            raise fx.CantRead(label)
    elif t == "vocabulary":
        if label in ("Name", "Word", "Term"):
            b["term"] = v
        elif label == "Means" and b.get("kind", "definition") == "definition":
            b["text"] = v
        elif label == "Values":
            b["values"] = fx.parse_list(v)
        elif label == "Code map":
            b["entries"] = fx.parse_code_map(v)
        else:
            raise fx.CantRead(label)
    elif t == "alias":
        if label in ("Name", "Word", "Term"):
            b["term"] = v
        elif label == "Means":
            b["means"] = v
        else:
            raise fx.CantRead(label)
    elif t in ("customer", "competitor") and label == "Name":
        b["name"] = v
    elif t == "watch":
        unit = ctx.records.get(("metric", str(p.watch.get("metric"))), {}).get("unit")
        if label == "Tell me when" and p.watch.get("kind") == "value":
            p.watch["direction"], p.watch["threshold"] = fx.parse_watch(v, unit)
        elif label == "Who":
            p.watch["owner"] = "" if v in ("—", "-") else v
        elif label == "Name":
            p.watch["label"] = v
        else:
            raise fx.CantRead(label)
    else:
        raise fx.CantRead(label)


# --- the draft -----------------------------------------------------------------------------------


class Drafter:
    def __init__(
        self,
        s: Session,
        settings: Settings,
        company: Company,
        today: dt.date,
        *,
        preview: Any = None,
    ) -> None:
        self.s, self.settings, self.company, self.today = s, settings, company, today
        self.preview = preview
        self.now: Doc = build(s, settings, company, today)
        self.cur = {e.ref: e for e in self.now.entries()}
        self.cur_by_key = {(e.type, e.key): e for e in self.now.entries()}
        self.records = _records(s)
        self.ctx = fx.Ctx.of(self.records, _refs(s), today)
        self.rows: list[dict[str, Any]] = []
        self.unread: list[dict[str, Any]] = []  # for the model: entries code couldn't read
        self.worked: list[str] = []
        self.removed_metrics: set[str] = set()
        self.previewed = 0

    # the exported entry's fields, the uploaded ones, the page's now
    def compare(self, ref: str, snap: dict[str, Any], w: Written) -> None:
        type_, key = str(snap["type"]), str(snap["key"])
        cur = self.cur_by_key.get((type_, key))
        sf: dict[str, str] = {k: norm(v) for k, v in dict(snap["fields"]).items()}
        worked = set(snap.get("worked") or [])
        changed: dict[str, str] = {}
        if norm(w.title) != norm(str(snap["title"])) and type_ not in ("proposal", "question"):
            changed["Name"] = w.title
        for label, value in w.fields.items():
            if label == ANSWER or (label not in sf and label != "Name"):
                continue
            if label in worked:
                if norm(value) != sf.get(label, ""):
                    self.worked.append(ref)
                continue
            if norm(value) != sf.get(label, ""):
                changed[label] = value
        if type_ in ("proposal", "question"):
            ans = norm(w.fields.get(ANSWER, ""))
            if ans:
                self.answer(ref, type_, key, str(snap["title"]), ans, w)
            return
        if not changed:
            return
        if cur is None:  # gone from the page since the document was made
            self.rows.append(
                _row(
                    "check",
                    ref,
                    str(snap["title"]),
                    ref[0],
                    conflict="Removed on the page after this document was made, so your "
                    "changes to it can’t be applied.",
                    ticked=False,
                )
            )
            return
        page = {k: norm(v) for k, v in cur.snapshot()["fields"].items()}
        page["Name"] = norm(cur.title)
        sf["Name"] = norm(str(snap["title"]))
        self.entry_change(ref, cur, changed, sf, page, w)

    def entry_change(
        self,
        ref: str,
        cur: Entry,
        changed: dict[str, str],
        before: dict[str, str],
        page: dict[str, str],
        w: Written,
    ) -> None:
        type_, key = cur.type, cur.key
        p = Pending(type_, key, self.records.get((type_, key)))
        if type_ == "watch":
            p.watch = self._watch(key)
        if type_ == "materiality" and p.body is None:
            p.body = {}
        diffs, conflicts = [], []
        for label, value in changed.items():
            try:
                read_field(p, label, value, self.ctx)
            except fx.CantRead:
                p.unread[label] = value
                continue
            diffs.append(
                {
                    "label": "" if label == "Name" else label,
                    "before": page.get(label, ""),
                    "after": norm(value),
                }
            )
            if page.get(label, "") != before.get(label, page.get(label, "")):
                conflicts.append((label, page.get(label, ""), norm(value)))
        if p.unread:
            self.unread.append(
                {
                    "ref": ref,
                    "title": cur.title,
                    "type": type_,
                    "key": key,
                    "exported": {k: before.get(k, "") for k in p.unread},
                    "written": dict(p.unread),
                    "text": w.text(),
                }
            )
        if not diffs:
            return
        if type_ in ("setting",):
            return
        act = self._act(p)
        conflict = None
        if conflicts:
            label, now_v, doc_v = conflicts[0]
            rec_from = self._changed_on(type_, key)
            conflict = (
                f"Changed on the page to {now_v}{rec_from}, after this document was made. "
                f"Left as {now_v}; tick to use your document’s {doc_v}."
            )
        row = _row(
            "check" if conflict else "change",
            ref,
            cur.title,
            ref[0],
            diffs=diffs,
            act=act,
            conflict=conflict,
            ticked=not conflict,
        )
        self.rows.append(row)
        rename = self._rename(p, ref, cur, changed)
        if rename is not None:
            self.rows.append(rename)

    def _rename(
        self, p: Pending, ref: str, cur: Entry, changed: dict[str, str]
    ) -> dict[str, Any] | None:
        """#178: a goal whose target changed and whose name carries the old target gets its own
        ticked row, "Name: … → …", as in the goal editor; unticked, the old name stays. It
        follows its target's row: applied only with it (flow.apply)."""
        if p.type != "goal" or "Target" not in changed or "Name" in changed or p.body is None:
            return None
        from othor.ontology.goal_names import name_line, renamed

        was = self.records.get(("goal", p.key)) or {}
        unit = self.records.get(("metric", str(p.body.get("metric"))), {}).get("unit")
        old_name = str(was.get("name") or cur.title)
        new_name = renamed(old_name, unit, was.get("target"), p.body.get("target"))
        if not new_name:
            return None
        body = {**was, "name": new_name}
        return _row(
            "rename",
            ref,
            cur.title,
            ref[0],
            lines=[name_line(old_name, new_name)],
            act={
                "changes": [{"op": "put", "type": "goal", "key": p.key, "body": body}],
                "follows": ref,
            },
        )

    def _changed_on(self, type_: str, key: str) -> str:
        from othor.ontology.models import OntologyRecord

        r = self.s.scalars(
            sa.select(OntologyRecord).where(
                OntologyRecord.type == type_,
                OntologyRecord.key == key,
                OntologyRecord.status == "active",
            )
        ).first()
        if r is None or not r.created_at:
            return ""
        return f" on {fmt.day_month(r.created_at.date())} (v{r.version_from})"

    def _watch(self, wid: str) -> dict[str, Any]:
        import uuid

        from othor.engine.models import Watch

        try:
            w = self.s.scalars(sa.select(Watch).where(Watch.id == uuid.UUID(wid))).first()
        except ValueError:
            w = None
        if w is None:
            return {}
        ind = dict(w.indicator or {})
        return {
            "id": wid,
            "metric": ind.get("metric"),
            "kind": ind.get("kind"),
            "indicator": ind,
            "threshold": w.threshold,
            "direction": w.direction,
            "owner": w.owner_name,
            "label": w.label,
            "since": w.since.isoformat(),
        }

    def _act(self, p: Pending) -> dict[str, Any]:
        act: dict[str, Any] = {"changes": []}
        if p.type == "watch":
            act["watch_stop"] = [p.watch["id"]]
            act["watch_start"] = [
                {k: p.watch[k] for k in ("label", "indicator", "threshold", "direction", "owner")}
            ]
            return act
        if p.body is not None:
            act["changes"].append({"op": "put", "type": p.type, "key": p.key, "body": p.body})
        act["changes"] += p.extra
        if p.areas:
            act["areas"] = p.areas
        return act

    # answers on S and Q
    def answer(self, ref: str, type_: str, key: str, title: str, text: str, w: Written) -> None:
        import uuid

        from othor.engine.models import Proposal
        from othor.ontology.models import Question

        kind = fx.answer_kind(text)
        if type_ == "proposal":
            p = self.s.scalars(sa.select(Proposal).where(Proposal.id == uuid.UUID(key))).first()
            if p is None or p.status != "open":
                return
            if kind is None:
                self.unread.append(
                    {
                        "ref": ref,
                        "title": title,
                        "type": "proposal",
                        "key": key,
                        "exported": {},
                        "written": {ANSWER: text},
                        "text": w.text(),
                    }
                )
                return
            from othor.web.home_view import proposal_row

            line = str(proposal_row(p).get("line") or "")
            self.rows.append(
                _row(
                    "accept" if kind == "yes" else "decline",
                    ref,
                    title,
                    ref[0],
                    after="Yes" if kind == "yes" else "No",
                    lines=[line]
                    if kind == "yes" and line
                    else ([] if kind == "yes" else ["Not suggested again"]),
                    act={"proposal": {"id": key, "accept": kind == "yes"}},
                )
            )
            return
        q = self.s.scalars(sa.select(Question).where(Question.id == uuid.UUID(key))).first()
        if q is None or q.status == "answered":
            return
        choice = self._reply(q, text)
        if choice is not None:
            from othor.home import answers

            changes, _out, _said = answers.changes_for_reply(self.s, q, choice, self.today)
            if changes:
                self.rows.append(
                    _row(
                        "answer",
                        ref,
                        title,
                        "Q",
                        after=choice,
                        act={"question": {"id": key, "choice": choice}},
                    )
                )
                return
        self.unread.append(
            {
                "ref": ref,
                "title": title,
                "type": "question",
                "key": key,
                "exported": {},
                "written": {ANSWER: text},
                "text": w.text(),
            }
        )

    @staticmethod
    def _reply(q: Any, text: str) -> str | None:
        replies = list(q.quick_replies or [])
        t = norm(text).casefold().strip(" .")
        same = [r for r in replies if norm(r).casefold() == t]
        if same:
            return str(same[0])
        near = [r for r in replies if norm(r).casefold().startswith(t)]
        return str(near[0]) if len(near) == 1 else None

    # removals
    def removals(self, snap: dict[str, Any], present: set[str], sections: set[str]) -> None:
        gone: dict[str, list[str]] = {}
        for ref, e in snap.items():
            if ref in present or e["type"] not in REMOVABLE:
                continue
            gone.setdefault(ref[0], []).append(ref)
        for prefix, refs in gone.items():
            in_snap = [r for r in snap if r[0] == prefix and snap[r]["type"] in REMOVABLE]
            if prefix not in sections and len(refs) == len(in_snap):
                if prefix not in SECTION_REMOVABLE:
                    continue
                n = len(refs)
                title = TITLE_OF[prefix]
                acts = [self._remove_act(snap[r]) for r in refs]
                self.rows.append(
                    _row(
                        "remove",
                        None,
                        f"{title} ({N.count(n)}) aren’t in your document · left as they are",
                        prefix,
                        lines=[f"Tick to remove all {N.count(n)}"],
                        ticked=False,
                        act=_merge_acts(acts),
                    )
                )
                continue
            for r in refs:
                e = snap[r]
                if (e["type"], e["key"]) not in self.cur_by_key and e["type"] != "watch":
                    continue  # already gone from the page
                if e["type"] == "metric":
                    self.removed_metrics.add(str(e["key"]))
        for prefix, refs in gone.items():
            in_snap = [r for r in snap if r[0] == prefix and snap[r]["type"] in REMOVABLE]
            if prefix not in sections and len(refs) == len(in_snap):
                continue
            for r in refs:
                e = snap[r]
                if (e["type"], e["key"]) not in self.cur_by_key:
                    continue
                readers = self.readers(str(e["type"]), str(e["key"]))
                was = self.cur_by_key[(e["type"], e["key"])]
                lines = ["Deleted from your document"]
                if readers:
                    self.rows.append(
                        _row(
                            "check",
                            r,
                            was.title,
                            r[0],
                            diffs=[{"label": "", "before": was.title, "after": ""}],
                            lines=lines + readers,
                            ticked=False,
                            conflict="Other entries read it; removing it changes them too.",
                            act=self._remove_act(e),
                        )
                    )
                else:
                    self.rows.append(
                        _row(
                            "remove",
                            r,
                            was.title,
                            r[0],
                            diffs=[{"label": "", "before": was.title, "after": ""}],
                            lines=lines,
                            act=self._remove_act(e),
                        )
                    )

    def _remove_act(self, e: dict[str, Any]) -> dict[str, Any]:
        if e["type"] == "watch":
            return {"watch_stop": [str(e["key"])]}
        return {"changes": [{"op": "retire", "type": e["type"], "key": e["key"], "body": None}]}

    def readers(self, type_: str, key: str) -> list[str]:
        """What else reads a record the document removes (each named, with its id)."""
        from othor.ontology.types import walk
        from othor.web.ontology_view import in_briefs

        if type_ not in ("metric", "breakdown", "vocabulary"):
            return []
        out = []
        ref = {(e.type, e.key): e.ref for e in self.now.entries()}
        for (t, k), b in self.records.items():
            if (t, k) == (type_, key):
                continue
            name = str(b.get("name") or b.get("text") or k)
            r = ref.get((t, k), "")
            if type_ == "metric":
                if t == "goal" and b.get("metric") == key:
                    out.append(f"Your goal {r} reads it")
                elif t == "metric" and any(
                    n.get("metric") == key for n in walk(b.get("formula")) if b.get("formula")
                ):
                    out.append(f"{name} ({r}) is worked out from it")
                elif t == "rule" and (key in (b.get("over") or []) or b.get("metric") == key):
                    out.append(f"The rule {r} reads it")
            elif type_ == "breakdown" and t == "metric" and key in (b.get("breakdowns") or []):
                out.append(f"{name} ({r}) is broken down by it")
            elif type_ == "vocabulary" and (b.get("vocabulary") == key):
                out.append(f"{name} ({r}) reads it")
        if type_ == "metric":
            for brief in sorted(in_briefs(self.s).get(key, [])):
                out.append(f"The {brief} brief shows it")
        return out[:5]

    # a new entry (an id the export didn't have, or a heading without one)
    def add(self, w: Written) -> None:
        prefix = w.prefix or ""
        f = w.fields
        body: dict[str, Any] | None = None
        type_ = ""
        try:
            if prefix == "G" and {"Number", "Target", "By"} <= set(f):
                k = self.ctx.find("metric", f["Number"])
                if k is None:
                    raise fx.CantRead("number")
                unit = self.records.get(("metric", k), {}).get("unit")
                body = fx.parse_target(f["Target"], unit, {"name": w.title, "metric": k})
                body.setdefault("aggregate", "value")
                body["by"] = fx.parse_date(f["By"]).isoformat()
                type_ = "goal"
            elif prefix == "W" and f.get("Means"):
                type_, body = (
                    "vocabulary",
                    {"term": w.title, "text": norm(f["Means"]), "kind": "definition"},
                )
            elif prefix == "O":
                type_ = "owner"
                body = {
                    "name": w.title,
                    "role": norm(f.get("Role", "")),
                    "areas": fx.parse_owns(f.get("Owns", ""), self.ctx),
                }
            elif prefix == "P" and f.get("When"):
                type_ = "known_pattern"
                body = {
                    "name": w.title,
                    "window": fx.parse_window(f["When"], {}),
                    "metrics": fx.parse_metrics(f.get("Numbers it covers", ""), self.ctx),
                    "confirmed": True,
                }
            elif prefix == "B" and f.get("Text"):
                type_, body = "business_fact", {"text": norm(f["Text"]), "kind": "other"}
            elif prefix == "T" and f.get("Number") and f.get("Tell me when"):
                k = self.ctx.find("metric", f["Number"])
                if k is None:
                    raise fx.CantRead("number")
                unit = self.records.get(("metric", k), {}).get("unit")
                direction, threshold = fx.parse_watch(f["Tell me when"], unit)
                self.rows.append(
                    _row(
                        "add",
                        w.ref,
                        w.title,
                        "T",
                        after=f"{w.title}: tell me when {norm(f['Tell me when'])}",
                        act={
                            "watch_start": [
                                {
                                    "label": w.title,
                                    "indicator": {"kind": "value", "metric": k},
                                    "threshold": threshold,
                                    "direction": direction,
                                    "owner": norm(f.get("Who", "")),
                                }
                            ]
                        },
                    )
                )
                return
        except fx.CantRead:
            body = None
        if body is None:
            self.unread.append(
                {
                    "ref": w.ref or "",
                    "title": w.title,
                    "type": "new",
                    "key": "",
                    "section": prefix,
                    "exported": {},
                    "written": dict(f),
                    "text": w.text(),
                }
            )
            return
        from othor.ontology.types import validate_body

        key = fx.slug(str(body.get("name") or body.get("term") or w.title))
        while (type_, key) in self.records:
            key = key[:56] + "_new"
        try:
            body = validate_body(type_, body)
        except ValueError:
            self.unread.append(
                {
                    "ref": w.ref or "",
                    "title": w.title,
                    "type": "new",
                    "key": "",
                    "section": prefix,
                    "exported": {},
                    "written": dict(f),
                    "text": w.text(),
                }
            )
            return
        self.rows.append(
            _row(
                "add",
                w.ref,
                w.title,
                prefix or "B",
                after=self._line(type_, key, body),
                act={"changes": [{"op": "put", "type": type_, "key": key, "body": body}]},
            )
        )

    def _line(self, type_: str, key: str, body: dict[str, Any]) -> str:
        from types import SimpleNamespace

        from othor.web.ontology_view import line

        if type_ == "goal":
            from othor.ontology.goal_targets import goal_text

            unit = self.records.get(("metric", str(body.get("metric"))), {}).get("unit")
            names = self.ctx.metric_names
            text = goal_text(body, unit, names)
            ref = next(
                (
                    e.ref
                    for e in self.now.entries()
                    if e.type == "metric" and e.key == body.get("metric")
                ),
                "",
            )
            name = names.get(str(body.get("metric")), "")
            return text.replace(name, f"{name} ({ref})", 1) if ref and name else text
        if type_ == "vocabulary" and body.get("text"):
            return str(body["text"])  # the title already names the word
        return line(SimpleNamespace(type=type_, key=key, body=body))

    # the whole list
    def chat_rows(self, model_used: bool) -> None:
        for u in self.unread:
            quote = "; ".join(f"{v}" for v in u["written"].values() if v) or u["text"][:300]
            prefix = (u.get("ref") or u.get("section") or "B")[:1] or "B"
            self.rows.append(
                _row(
                    "chat",
                    u.get("ref"),
                    u["title"],
                    prefix,
                    lines=[FOR_CHAT],
                    quote=quote[:300],
                    chat=f"{u.get('ref') or u['title']}: {quote[:280]}",
                )
            )

    def finish(self) -> None:
        """Effects (code), contradictions, grouping and order."""
        for r in self.rows:
            if r["kind"] in ("change", "add", "check") and r["act"].get("changes"):
                self._effect(r)
            if r["kind"] in ("change", "add", "check"):
                for c in r["act"].get("changes") or []:
                    if (
                        c["type"] == "goal"
                        and c["body"]
                        and c["body"].get("metric") in (self.removed_metrics)
                    ):
                        ref = next(
                            (
                                e.ref
                                for e in self.now.entries()
                                if e.type == "metric" and e.key == c["body"]["metric"]
                            ),
                            "",
                        )
                        r["kind"], r["badge"], r["ticked"] = "check", BADGES["check"], False
                        r["conflict"] = f"This goal reads {ref}, which your document removes."
        order = {t: i for i, (_ps, t) in enumerate(GROUPS)}
        self.rows.sort(
            key=lambda r: (
                order[r["group"]],
                NUMBER_OF.get(r["prefix"], 99),
                _refnum(r["ref"]),
                r["kind"] == "chat",
            )
        )
        for i, r in enumerate(self.rows, 1):
            r["id"] = f"r{i}"

    def _effect(self, r: dict[str, Any]) -> None:
        from othor.home import changes as hc

        changes = [c for c in r["act"]["changes"]]
        # today's value before → after for the first 3 rows that change a number's meaning (the
        # bounded read-only preview); the others say so after tonight's run
        preview = self.preview if self.previewed < hc.PREVIEW_METRICS else None
        try:
            eff = hc.effect(
                self.s,
                self.company,
                changes[0],
                also=changes[1:],
                preview=preview,
                today=self.today if preview else None,
            )
        except Exception:  # the structure only; the night computes it
            return
        if eff.metrics and preview is not None:
            self.previewed += 1
        elif eff.metrics and self.preview is not None:
            eff.note = hc.AFTER_TONIGHT
        if eff.error:
            r["kind"], r["badge"], r["ticked"] = "check", BADGES["check"], False
            r["conflict"] = f"{CANT_COMPUTE}: {eff.error.split(': ', 1)[-1].rstrip('.')}."
            return
        lines = []
        for c in changes:
            if c["type"] == "goal" and c["op"] == "put":
                lines += self._chance(c)
        lines += [f"Today: {b} → {a}" for _n, b, a in hc.moved(eff.values)]  # never "1% → 1%"
        if eff.note:
            lines.append(eff.note)
        if eff.briefs:
            lines.append(
                "Read by the "
                + ", ".join(eff.briefs)
                + (" brief" if len(eff.briefs) == 1 else " briefs")
            )
        for p in eff.patterns:
            lines.append(
                (
                    "Sweep doesn’t report "
                    if p.startswith("+")
                    else "Sweep reports again from tonight: "
                )
                + p[2:]
            )
        for c in changes:
            if c["op"] == "retire" and c["type"] == "metric":
                n = self._open_findings(c["key"])
                if n:
                    lines.append(f"Its {N.count(n)} open finding{'s' if n != 1 else ''} close")
        r["lines"] = [x for x in r["lines"] if x] + lines

    def _chance(self, c: dict[str, Any]) -> list[str]:
        """A goal's chance before → after, from the stored forecast of record (the same function
        as the night's goal test); a new goal or a new number waits for tonight's run."""
        from othor.engine.forecast.goals_v2 import WIDTH_SD, probability
        from othor.engine.store import read_json
        from othor.web import ontology_view as ov

        rd = ov.run_data(self.s, self.settings)
        if rd.files is None:
            return []
        fc = read_json(rd.files.outputs / "forecasts.json") or {}
        g = next((x for x in fc.get("goals_v2") or [] if x.get("key") == c["key"]), None)
        b = c["body"]
        if g is None or g.get("probability") is None:
            return ["Chance of reaching it from tonight’s run"]
        was = self.records.get(("goal", c["key"]), {})
        same = all(str(was.get(k)) == str(b.get(k)) for k in ("metric", "by", "aggregate"))
        if not same or g.get("p10") is None:
            return [
                f"Chance of reaching it: {g['probability']}% now; the new one from tonight’s run"
            ]
        sd = (float(g["p90"]) - float(g["p10"])) / WIDTH_SD
        new = probability(
            float(g["projection"]),
            sd,
            float(Decimal(str(b["target"]))),
            str(b.get("direction", "at_least")),
        )
        return [f"Chance of reaching it: {g['probability']}% → {new}%"]

    def _open_findings(self, metric: str) -> int:
        from othor.engine.models import Finding
        from othor.web.home_view import latest_run

        run = latest_run(self.s)
        if run is None:
            return 0
        return int(
            self.s.scalar(
                sa.select(sa.func.count())
                .select_from(Finding)
                .where(
                    Finding.run_id == run.id,
                    Finding.metric == metric,
                    Finding.status == "open",
                )
            )
            or 0
        )


def _refnum(ref: str) -> int:
    try:
        return int(ref[1:])
    except ValueError:
        return 9999


def _merge_acts(acts: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"changes": [], "watch_stop": []}
    for a in acts:
        out["changes"] += a.get("changes") or []
        out["watch_stop"] += a.get("watch_stop") or []
    return out


def draft(
    s: Session,
    settings: Settings,
    company: Company,
    sp: Split,
    today: dt.date,
    *,
    gateway: Any = None,
    preview: Any = None,
) -> dict[str, Any]:
    """The change list for one uploaded document (call inside the company's tenant scope)."""
    d = Drafter(s, settings, company, today, preview=preview)
    export = find_export(s, sp.doc_id)
    notes: dict[str, Any] = {"own": export is None, "matched": 0}
    if export is not None:
        snap = dict(export.entries or {})
        notes.update(
            export_id=str(export.id),
            version=export.version,
            made=export.created_at.date().isoformat() if export.created_at else None,
        )
        written = sp.by_ref()
        notes["matched"] = sum(1 for r in written if r in snap)
        for ref, w in written.items():
            if ref in snap:
                d.compare(ref, snap[ref], w)
        d.removals(snap, set(written), sp.prefixes())
        for w in sp.entries:
            if (w.ref is None and w.prefix) or (
                w.ref and w.ref not in snap and w.ref[0] in "GOPWBT" and w.ref not in d.ctx.refs
            ):
                d.add(w)
            elif w.ref and w.ref not in snap:
                d.unread.append(
                    {
                        "ref": w.ref,
                        "title": w.title,
                        "type": "new",
                        "key": "",
                        "section": w.ref[0],
                        "exported": {},
                        "written": dict(w.fields),
                        "text": w.text(),
                    }
                )
    else:
        own(d, sp)
        notes["matched"] = len([r for r in d.rows])
    if len(d.rows) + len(d.unread) > MAX_ROWS:
        raise TooMany(len(d.rows) + len(d.unread))
    model_used = None
    if d.unread or (export is None and sp.text.strip()):
        from othor.bm_document import model_read

        model_used = model_read.read(d, sp, gateway, own=export is None)
    d.chat_rows(bool(model_used))
    d.finish()
    notes["worked"] = sorted(set(d.worked), key=lambda r: (r[0], _refnum(r)))
    notes["model"] = model_used  # True: read; False: unavailable; None: not needed
    notes["entries"] = len(sp.entries)
    return {"rows": d.rows, "notes": notes}


def own(d: Drafter, sp: Split) -> None:
    """A document of the owner's own: entries matched to the Business Model by their ids (this
    company's own numbering) or by name; their "Label: value" lines read as in an export. The
    rest is the model's (with its quote) or the chat's. No removals: what a document of their
    own leaves out isn't read as "remove"."""
    by_title: dict[str, Entry] = {}
    for e in d.now.entries():
        by_title.setdefault(norm(e.title).casefold(), e)
        if e.type == "metric":
            for t, m in d.ctx.aliases.items():
                if m == norm(e.title).casefold():
                    by_title.setdefault(t, e)
    for w in sp.entries:
        cur = d.cur.get(w.ref) if w.ref else by_title.get(norm(w.title).casefold())
        if cur is None:
            if w.fields or w.free:
                d.unread.append(
                    {
                        "ref": "",
                        "title": w.title,
                        "type": "new",
                        "key": "",
                        "section": w.prefix or "",
                        "exported": {},
                        "written": dict(w.fields),
                        "text": w.text(),
                    }
                )
            continue
        snap = cur.snapshot()
        if cur.type in ("proposal", "question"):
            ans = norm(w.fields.get(ANSWER, ""))
            if ans:
                d.answer(cur.ref, cur.type, cur.key, cur.title, ans, w)
            continue
        page = {k: norm(v) for k, v in snap["fields"].items()}
        changed = {
            k: v
            for k, v in w.fields.items()
            if k in page and k not in snap["worked"] and norm(v) != page[k]
        }
        if changed:
            d.entry_change(cur.ref, cur, changed, page, page, w)
        if w.free:  # their own words under a matched heading: the model's, or the chat's
            d.unread.append(
                {
                    "ref": cur.ref,
                    "title": cur.title,
                    "type": cur.type,
                    "key": cur.key,
                    "exported": {},
                    "written": {"Text": " ".join(w.free)},
                    "text": w.text(),
                }
            )
