# SPDX-License-Identifier: Apache-2.0
"""An old run's issues made again, kept beside the run (0.50.1 speed fix): written once in
canonical bytes, read back the same, never read for another key, outside the run's sealed
inputs and outputs, and inside the company's folder the purge removes."""

from __future__ import annotations

import uuid
from pathlib import Path

from othor.briefs import made_cache
from othor.core.config import Settings
from othor.engine.store import RunFiles

RUN = uuid.UUID("11111111-1111-1111-1111-111111111111")
MADE = {
    ("b2", 1): {"title": "Two", "items": [{"fingerprint": "f", "line": "₹1.2 Cr"}]},
    ("b1", 3): {"title": "One", "tokens": {"t1": {"v": "12"}}},
}


def _key(now: bool = True, **kw: object) -> dict[str, object]:
    args: dict[str, object] = {
        "style": "11",
        "rules_v": "12",
        "names": {"erp_db": "Our ERP"},
        "release": "0.50.1",
        **kw,
    }
    return made_cache.key(RUN, now, **args)  # type: ignore[arg-type]


def _run_dir(tmp_path: Path) -> Path:
    files = RunFiles(tmp_path / "runs", RUN)
    files.outputs.mkdir(parents=True)
    files.inputs.mkdir(parents=True)
    return files.root


def test_written_once_read_back_the_same_in_the_same_bytes(tmp_path: Path) -> None:
    root = _run_dir(tmp_path)
    k = _key()
    assert made_cache.read(root, k) is None
    data = made_cache.encode(k, MADE)
    assert data == made_cache.encode(k, dict(reversed(list(MADE.items()))))  # same inputs, bytes
    out = made_cache.write(root, k, data)
    assert out is not None and out.read_bytes() == data
    assert made_cache.read(root, k) == MADE == made_cache.decode(data)
    assert made_cache.ready(root, [k]) and not made_cache.ready(root, [k, _key(now=False)])
    # beside the run's sealed files, never in them
    assert out.parent == root / "derived"
    assert not any(p.name.startswith("made_") for p in root.rglob("*") if "derived" not in p.parts)
    # no half-written file is left beside it
    assert [p.name for p in out.parent.iterdir()] == [out.name]


def test_any_change_in_the_key_is_another_file(tmp_path: Path) -> None:
    root = _run_dir(tmp_path)
    k = _key()
    made_cache.write(root, k, made_cache.encode(k, MADE))
    for other in (
        _key(now=False),
        _key(style="12"),
        _key(rules_v="13"),
        _key(names={"erp_db": "The ERP"}),
        _key(names={}),
        _key(release="0.50.2"),
        _key(currency="USD"),  # 0.52: made in the company's currency now, not the run's
    ):
        assert made_cache.path(root, other) != made_cache.path(root, k)
        assert made_cache.read(root, other) is None


def test_a_file_whose_key_differs_inside_is_never_read(tmp_path: Path) -> None:
    root = _run_dir(tmp_path)
    k = _key()
    p = made_cache.path(root, k)
    p.parent.mkdir()
    p.write_bytes(made_cache.encode({**k, "run": "another"}, MADE))
    assert made_cache.read(root, k) is None
    p.write_text("{not json")
    assert made_cache.read(root, k) is None  # unreadable: made again, never an error


def test_a_new_key_removes_the_same_makes_old_file_only(tmp_path: Path) -> None:
    root = _run_dir(tmp_path)
    old, own = _key(release="0.50.0"), _key(now=False)
    made_cache.write(root, old, made_cache.encode(old, MADE))
    made_cache.write(root, own, made_cache.encode(own, MADE))
    new = _key()
    made_cache.write(root, new, made_cache.encode(new, MADE))
    assert not made_cache.path(root, old).exists()
    assert made_cache.path(root, own).exists() and made_cache.path(root, new).exists()


def test_a_run_folder_gone_writes_nothing(tmp_path: Path) -> None:
    k = _key()
    assert made_cache.write(tmp_path / "gone", k, made_cache.encode(k, MADE)) is None
    assert not (tmp_path / "gone").exists()


def test_it_lives_in_the_company_folder_the_purge_removes(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, env="test", data_dir=str(tmp_path))  # type: ignore[call-arg]
    cid = uuid.uuid4()
    files = RunFiles(settings.runs_dir(cid), RUN)
    files.outputs.mkdir(parents=True)
    k = _key()
    out = made_cache.write(files.root, k, made_cache.encode(k, MADE))
    assert out is not None
    out.relative_to(settings.company_dir(cid))  # `purging.tick` removes this folder whole


def test_a_make_in_the_runs_own_currency_keeps_its_key() -> None:
    """0.52: only a make in another currency than the run's own names one, so a cache written
    before 0.52 (and every run whose company kept its currency) is still read."""
    assert "currency" not in _key() and _key(currency="") == _key()
    assert _key(currency="USD")["currency"] == "USD"
    assert made_cache.path(Path("r"), _key(currency="USD")).name.endswith("_USD.json")
