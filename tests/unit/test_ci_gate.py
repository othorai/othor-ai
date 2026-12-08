# SPDX-License-Identifier: Apache-2.0
"""#194 (0.42.3): the deploy gate accepts main's merge commit when the merged pull request's head
passed ci and main has the same files; anything else is refused."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parents[2] / "deploy" / "aws" / "ci" / "ci-gate.sh"
MAIN = "a" * 40
HEAD = "b" * 40

# a stand-in for `gh`: answers from a JSON file and applies the --jq filter with jq
FAKE_GH = r"""#!/usr/bin/env bash
set -euo pipefail
data="$FAKE_GH_DATA"
jqf=""; args=("$@")
for ((i=0; i<${#args[@]}; i++)); do
  [ "${args[$i]}" = --jq ] && jqf="${args[$((i+1))]}"
done
if [ "$1" = run ]; then
  for ((i=0; i<${#args[@]}; i++)); do [ "${args[$i]}" = --commit ] && c="${args[$((i+1))]}"; done
  jq -c --arg c "$c" '.runs[$c] // []' "$data" | jq -r "$jqf"
elif [ "$1" = api ]; then
  path="$2"
  if [[ "$path" == */pulls ]]; then jq -c '.pulls' "$data" | jq -r "$jqf"
  else
    s="${path##*/}"
    jq -c --arg s "$s" '{commit: {tree: {sha: .trees[$s]}}}' "$data" | jq -r "$jqf"
  fi
fi
"""

needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
# the deploy gate and its workflow stay private (scripts/export_public.py): in the public tree
# these tests have nothing to test
needs_gate = pytest.mark.skipif(not GATE.exists(), reason="the deploy gate isn't in this tree")


def _run(tmp_path: Path, data: dict, sha: str = MAIN) -> subprocess.CompletedProcess[str]:
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    gh = bin_ / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "data.json").write_text(json.dumps(data))
    env = {
        **os.environ,
        "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GH_DATA": str(tmp_path / "data.json"),
        "GITHUB_REPOSITORY": "othorai/othorai",
        "GH_TOKEN": "x",
    }
    bash = shutil.which("bash") or "/bin/bash"
    return subprocess.run(
        [bash, str(GATE), sha], env=env, capture_output=True, text=True, check=False
    )


def _ok(conclusion: str = "success") -> list[dict[str, str]]:
    return [{"status": "completed", "conclusion": conclusion}]


def _merged_pr(merge_sha: str = MAIN) -> list[dict]:
    return [
        {
            "number": 201,
            "merged_at": "2026-11-29T06:00:00Z",
            "merge_commit_sha": merge_sha,
            "head": {"sha": HEAD},
        }
    ]


@needs_gate
@needs_jq
def test_ci_on_the_commit_itself_passes(tmp_path: Path) -> None:
    r = _run(tmp_path, {"runs": {MAIN: _ok()}, "pulls": [], "trees": {}})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ci passed on " + MAIN in r.stdout


@needs_gate
@needs_jq
def test_merged_pull_request_with_same_files_passes(tmp_path: Path) -> None:
    data = {"runs": {HEAD: _ok()}, "pulls": _merged_pr(), "trees": {MAIN: "t1", HEAD: "t1"}}
    r = _run(tmp_path, data)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull request #201" in r.stdout


@needs_gate
@needs_jq
def test_branch_not_up_to_date_is_refused(tmp_path: Path) -> None:
    data = {"runs": {HEAD: _ok()}, "pulls": _merged_pr(), "trees": {MAIN: "t1", HEAD: "t2"}}
    r = _run(tmp_path, data)
    assert r.returncode == 1
    assert "wasn't up to date" in r.stdout


@needs_gate
@needs_jq
def test_failed_pull_request_ci_is_refused(tmp_path: Path) -> None:
    data = {"runs": {HEAD: _ok("failure")}, "pulls": _merged_pr(), "trees": {MAIN: "t", HEAD: "t"}}
    r = _run(tmp_path, data)
    assert r.returncode == 1
    assert "(failure)" in r.stdout


@needs_gate
@needs_jq
def test_no_merged_pull_request_is_refused(tmp_path: Path) -> None:
    # an open PR that contains the commit, or one merged as a different commit, doesn't count
    open_pr = {"number": 7, "merged_at": None, "merge_commit_sha": MAIN, "head": {"sha": HEAD}}
    pulls = [*_merged_pr("c" * 40), open_pr]
    r = _run(tmp_path, {"runs": {HEAD: _ok()}, "pulls": pulls, "trees": {}})
    assert r.returncode == 1
    assert "no merged pull request" in r.stdout
    assert "null" not in r.stdout


@needs_gate
@needs_jq
def test_short_sha_is_refused(tmp_path: Path) -> None:
    r = _run(tmp_path, {"runs": {}, "pulls": [], "trees": {}}, sha="43c0c656")
    assert r.returncode == 1
    assert "full 40-character" in r.stdout


@needs_gate
def test_deploy_workflow_uses_the_gate() -> None:
    wf = (GATE.parents[3] / ".github" / "workflows" / "deploy.yml").read_text()
    assert 'deploy/aws/ci/ci-gate.sh "$GITHUB_SHA"' in wf
    assert "pull-requests: read" in wf


# #222 (30 Nov 2026): ci.yml's 'changes' job decides from the whole pull request ------------------

CI = GATE.parents[3] / ".github" / "workflows" / "ci.yml"


def _changes_step() -> dict:
    import yaml

    wf = yaml.safe_load(CI.read_text())
    return next(s for s in wf["jobs"]["changes"]["steps"] if s.get("id") == "diff")


def test_a_pull_request_is_diffed_against_its_base_not_the_previous_push() -> None:
    """A site-only follow-up commit on an open PR was diffed against `event.before` (the previous
    head), judged 'website only', and the matrix the ruleset requires never reported."""
    before = _changes_step()["env"]["BEFORE"]
    assert before.replace(" ", "") == (
        "${{github.event.pull_request.base.sha||github.event.before}}"
    )


def _git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    git = shutil.which("git") or "git"
    return subprocess.run(
        [git, *args], cwd=cwd, env=env, capture_output=True, text=True, check=True
    ).stdout.strip()


def _commit(repo: Path, path: str, text: str) -> str:
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", path)
    return _git(repo, "rev-parse", "HEAD")


def _decide(repo: Path, before: str, sha: str, tmp_path: Path) -> dict[str, str]:
    out = tmp_path / "out.txt"
    out.write_text("")
    env = {**os.environ, "BEFORE": before, "GITHUB_SHA": sha, "GITHUB_OUTPUT": str(out)}
    bash = shutil.which("bash") or "/bin/bash"
    script = _changes_step()["run"]
    subprocess.run([bash, "-e", "-c", script], cwd=repo, env=env, check=True, capture_output=True)
    return dict(line.split("=", 1) for line in out.read_text().split())


def test_a_site_only_follow_up_still_runs_the_tests_of_the_prs_code(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    base = _commit(repo, "othor/app.py", "x = 1\n")
    first = _commit(repo, "othor/app.py", "x = 2\n")  # the PR's code change
    head = _commit(repo, "othor_site/page.html", "<p>hi</p>\n")  # a site-only follow-up
    # from the PR's base: the code change is in it, so the full matrix runs
    assert _decide(repo, base, head, tmp_path)["code"] == "true"
    # the old way, from the previous push: 'website only' (kept as the reason for the fix)
    assert _decide(repo, first, head, tmp_path) == {"code": "false", "site": "true"}
