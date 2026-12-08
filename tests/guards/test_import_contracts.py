# SPDX-License-Identifier: Apache-2.0
"""The engine and scheduler never import othor.ai (non-negotiable 4, docs/06 guard 5)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_import_contracts_hold() -> None:
    exe = Path(sys.executable).with_name("lint-imports")
    out = subprocess.run([str(exe)], cwd=ROOT, capture_output=True, text=True, check=False)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "Engine, scheduler and charts never import the AI module" in out.stdout


def test_contract_catches_a_violation(tmp_path: Path) -> None:
    """Prove the contract is live: a temporary engine module importing othor.ai must fail.

    #303: on a copy of the package in tmp_path, never in the real tree, where the probe broke
    `test_import_contracts_hold` running on another xdist worker at the same moment."""
    import os
    import shutil
    import tomllib

    shutil.copytree(
        ROOT / "othor",
        tmp_path / "othor",
        ignore=lambda _d, names: [
            n for n in names if not (n.endswith(".py") or "." not in n) or n == "__pycache__"
        ],
    )
    (tmp_path / "othor" / "engine" / "_contract_probe.py").write_text(
        "import othor.ai  # noqa: F401\n"
    )
    # the repo's own contract, on the copy (the core only: othor_site and othor_ee aren't copied)
    conf = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["importlinter"]
    ai = next(c for c in conf["contracts"] if c["name"].startswith("Engine, scheduler and charts"))
    src, bad = (
        "".join("\n    " + m for m in ai[k]) for k in ("source_modules", "forbidden_modules")
    )
    (tmp_path / ".importlinter").write_text(
        "[importlinter]\nroot_package = othor\n\n[importlinter:contract:ai]\n"
        f"name = {ai['name']}\ntype = {ai['type']}\n"
        f"source_modules = {src}\nforbidden_modules = {bad}\n"
    )
    exe = Path(sys.executable).with_name("lint-imports")
    env = {**os.environ, "PYTHONPATH": str(tmp_path)}
    out = subprocess.run(
        [str(exe), "--no-cache", "--config", str(tmp_path / ".importlinter")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert out.returncode != 0, out.stdout + out.stderr
    assert "othor.engine._contract_probe -> othor.ai" in out.stdout, out.stdout + out.stderr
    assert not (ROOT / "othor" / "engine" / "_contract_probe.py").exists()


def test_a_run_loads_no_model_code() -> None:
    """At runtime too: importing everything a run uses (orchestrator, replay, scheduler) never
    loads othor.ai or the job handlers that use it (non-negotiable 4)."""
    code = (
        "import sys, othor.engine.orchestrator, othor.engine.replay, othor.engine.scheduler;"
        "bad = sorted(m for m in sys.modules if m.startswith(('othor.ai', 'othor.setup', "
        "'othor.jobs.runner', 'othor.jobs.label_job')));"
        "print(bad); sys.exit(1 if bad else 0)"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
