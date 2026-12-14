# SPDX-License-Identifier: Apache-2.0
"""An old run's issues made again, kept beside the run (0.50.1 speed fix, 6 Dec 2026).

A run sealed under an earlier figure style or earlier brief rules shows today's words: its issues
are made again from its sealed files, once by its own rules and once by today's
(`shown_issue._made`). That took seconds per run, and the result lived only in one web process's
memory, so after every deploy (and in each web process, and for every frozen company that never
gets a new night) the first Home, brief page, email or PDF paid it again: Home took 2.4–26 s on
othor.ai after 0.50 bumped the figure style.

This file keeps that result on disk: `<run dir>/derived/made_<own|now>_<key>.json`. It is a
**derived cache**, nothing more, like the page index (`othor.engine.page_index`): outside the run's
`inputs/` and `outputs/`, never part of the ledger, the run's hashes or anything `othor replay`
compares; the engine never reads it; it is not exported; the company purge removes it with the
company's folder. Deleting it is harmless: the next view makes it again.

The name carries everything the result depends on beyond the run's own sealed files: which make
(the run's own rules or today's), today's figure style and brief rules, the hash of the sources'
plain names, and the release (a release can change how `step.make` writes words without a new
style). Any change in them is another file; the old one is never read and is removed when the
new one is written. The file also repeats its key, checked on read. Same inputs, same bytes:
canonical JSON (sorted keys, no whitespace), written beside and moved in place, so a reader never
sees half a file and two processes writing at once both leave a whole one.

It holds brief text with figures, the same class of data as a stored issue (docs/security.md)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Any

log = logging.getLogger("othor.briefs.made_cache")

FOLDER = "derived"  # in the run's directory, beside inputs/ and outputs/
PREFIX = "made_"

Made = dict[tuple[str, int], dict[str, Any]]


def _safe(x: str) -> str:
    return "".join(c if c.isalnum() or c in "-." else "_" for c in x)


def key(
    run_id: Any,
    now: bool,
    style: str,
    rules_v: str,
    names: dict[str, str],
    release: str,
    *,
    currency: str = "",
) -> dict[str, Any]:
    """Everything a made-again run depends on beyond its sealed files; `currency` (0.52): the
    currency it is made in when that isn't the run's own (the company's changed since)."""
    k = {
        "run": str(run_id),
        "now": bool(now),
        "figure_style": str(style),
        "brief_rules": str(rules_v),
        "names": sorted([str(k), str(v)] for k, v in names.items()),
        "release": str(release),
    }
    if currency:
        k["currency"] = str(currency)
    return k


def _names_hash(k: dict[str, Any]) -> str:
    raw = json.dumps(k["names"], separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def path(run_dir: Path, k: dict[str, Any]) -> Path:
    """`<run dir>/derived/made_<own|now>_<style>_<rules>_<release>_<names hash>.json`."""
    which = "now" if k["now"] else "own"
    cur = f"_{_safe(k['currency'])}" if k.get("currency") else ""
    name = (
        f"{PREFIX}{which}_{_safe(k['figure_style'])}_{_safe(k['brief_rules'])}_"
        f"{_safe(k['release'])}_{_names_hash(k)}{cur}.json"
    )
    return run_dir / FOLDER / name


def read(run_dir: Path, k: dict[str, Any]) -> Made | None:
    """The stored result for this key, or None (none yet, another key's, or unreadable)."""
    p = path(run_dir, k)
    try:
        doc = json.loads(p.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        log.warning("a made-again file couldn't be read; it is made again", exc_info=True)
        return None
    if not isinstance(doc, dict) or doc.get("key") != k:
        return None
    try:
        return {(str(i["brief_id"]), int(i["version"])): i["issue"] for i in doc["issues"]}
    except (KeyError, TypeError, ValueError):
        return None


def encode(k: dict[str, Any], made: Made) -> bytes:
    """The file's bytes: canonical JSON, issues in (brief, version) order."""
    from othor.ontology.compiler.api import canonical

    issues = [{"brief_id": b, "version": v, "issue": made[(b, v)]} for b, v in sorted(made)]
    return canonical({"key": k, "issues": issues}).encode()


def decode(data: bytes) -> Made:
    doc = json.loads(data)
    return {(str(i["brief_id"]), int(i["version"])): i["issue"] for i in doc["issues"]}


def write(run_dir: Path, k: dict[str, Any], data: bytes) -> Path | None:
    """Write the bytes for this key and remove the same make's files of other keys. None when
    the run's directory is gone. Never fails its caller (the page): it only means the next
    view makes it again."""
    if not run_dir.is_dir():
        return None
    out = path(run_dir, k)
    tmp = out.with_name(f".{out.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        out.parent.mkdir(exist_ok=True)
        tmp.write_bytes(data)
        tmp.replace(out)
    except OSError:
        log.warning("a made-again file couldn't be written", exc_info=True)
        return None
    finally:
        tmp.unlink(missing_ok=True)
    which = f"{PREFIX}{'now' if k['now'] else 'own'}_"
    for old in out.parent.glob(f"{which}*.json"):
        if old != out:
            old.unlink(missing_ok=True)
    return out


def ready(run_dir: Path, keys: list[dict[str, Any]]) -> bool:
    """Every key's file is there."""
    return all(path(run_dir, k).exists() for k in keys)
