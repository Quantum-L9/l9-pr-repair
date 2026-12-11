"""A repair commits only inside its plan's mutation scope, or not at all.

The plan declares the scope (``RepairPlan.target_files``, admitted under the
write ceiling at planning time). Anything else that changes in the worktree
between apply and commit (a verification command that writes, a stray file)
must make the repair refuse, fail closed: no commit, no push, worktree rolled
back.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from pr_repair.config import AppConfig
from pr_repair.repair import repair_executor
from pr_repair.repair.repair_executor import execute_repair_plan
from pr_repair.types import (
    ExecutionMode,
    Finding,
    PRRef,
    RepairPlan,
    Severity,
    SourceName,
    TierLevel,
)
from pr_repair.workspace import git_ops
from pr_repair.workspace.git_ops import RepairScopeViolation, commit_changes


def _git(args: list[str], cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def _repo(tmp_path: Path) -> Path:
    _git(["init"], tmp_path)
    _git(["config", "user.email", "test@example.com"], tmp_path)
    _git(["config", "user.name", "Test User"], tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "note.md").write_text("one\nbad line\nthree\n", encoding="utf-8")
    _git(["add", "docs/note.md"], tmp_path)
    _git(["commit", "-m", "init"], tmp_path)
    _git(["checkout", "-b", "fix-branch"], tmp_path)
    return tmp_path


def _plan(verify: list[str]) -> RepairPlan:
    pr = PRRef(
        repo_owner="owner",
        repo_name="repo",
        pr_number=9,
        title="repair",
        head_branch="fix-branch",
        base_branch="main",
        head_sha="sha-9",
        is_draft=False,
        author="dev",
        labels=[],
    )
    finding = Finding(
        finding_id="f-9",
        pr_number=9,
        source_name=SourceName.agent_review,
        source_priority=100,
        severity=Severity.low,
        category="lint_failure",
        message="bad line",
        file_path="docs/note.md",
        line_start=2,
        line_end=2,
        suggested_fix="good line",
        repairable=True,
        confidence=0.9,
        fingerprint="fp-9",
        tier_impact=TierLevel.t1,
    )
    return RepairPlan(
        plan_id="plan-9",
        pr_ref=pr,
        targeted_findings=[finding],
        target_files=["docs/note.md"],
        target_tier=TierLevel.t1,
        protected_paths_touched=False,
        verification_command=verify,
        risk_level="low",
        approval_required=False,
        executable=True,
        execution_mode=ExecutionMode.repair_verify_and_push,
        rationale="safe",
    )


def _config(tmp_path: Path, verify: list[str]) -> AppConfig:
    return AppConfig(
        github_token="token",
        github_repository="owner/repo",
        verify_command=verify,
        mode=ExecutionMode.repair_verify_and_push,
        allow_push=True,
        output_dir=tmp_path.parent / "runtime",
        write_ceiling=TierLevel.t1,
    )


def _record_pushes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    pushes: list[str] = []
    monkeypatch.setattr(
        repair_executor, "push_changes", lambda branch, root=None: pushes.append(branch)
    )
    return pushes


WRITE_OUTSIDE_SCOPE = [
    "python",
    "-c",
    (
        "import pathlib; p = pathlib.Path('.github/workflows'); p.mkdir(parents=True, exist_ok=True);"
        " (p / 'injected.yml').write_text('on: push\\n')"
    ),
]


def test_a_repair_that_changes_a_path_outside_its_plan_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    pushes = _record_pushes(monkeypatch)
    head_before = _git(["rev-parse", "HEAD"], root).strip()

    with pytest.raises(RepairScopeViolation, match=r"\.github/"):
        execute_repair_plan(
            _plan(WRITE_OUTSIDE_SCOPE), _config(tmp_path, WRITE_OUTSIDE_SCOPE), root
        )

    assert pushes == [], "nothing outside the plan's scope may be pushed"
    assert _git(["rev-parse", "HEAD"], root).strip() == head_before, "no commit"
    assert not (root / ".github").exists(), "the out-of-scope write is rolled back"
    assert (root / "docs" / "note.md").read_text(encoding="utf-8").splitlines()[1] == "bad line"


def test_a_repair_inside_its_plan_commits_only_the_planned_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    pushes = _record_pushes(monkeypatch)
    verify = ["python", "-c", "print('verify')"]

    execution = execute_repair_plan(_plan(verify), _config(tmp_path, verify), root)

    assert execution.status == "completed"
    assert pushes == ["fix-branch"]
    committed = _git(["show", "--name-only", "--format=", "HEAD"], root).split()
    assert committed == ["docs/note.md"]


def test_commit_changes_refuses_any_path_outside_the_allowed_scope(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    (root / "docs" / "note.md").write_text("changed\n", encoding="utf-8")
    (root / "stray.txt").write_text("x\n", encoding="utf-8")
    head_before = _git(["rev-parse", "HEAD"], root).strip()

    with pytest.raises(RepairScopeViolation, match="stray.txt"):
        commit_changes("msg", root, allowed_paths=["docs/note.md"])

    assert _git(["rev-parse", "HEAD"], root).strip() == head_before


def test_commit_changes_refuses_an_empty_scope(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    (root / "docs" / "note.md").write_text("changed\n", encoding="utf-8")

    with pytest.raises(RepairScopeViolation):
        commit_changes("msg", root, allowed_paths=[])


def test_commit_changes_requires_a_declared_scope() -> None:
    with pytest.raises(TypeError):
        commit_changes("msg", Path("."))  # type: ignore[call-arg]


def test_git_ops_exposes_the_scope_violation_type() -> None:
    assert issubclass(git_ops.RepairScopeViolation, ValueError)


def test_a_hook_staged_out_of_scope_path_is_taken_back_off_head(tmp_path: Path) -> None:
    """A pre-commit hook that stages a stray file is caught after the commit,
    and the rejected commit does not stay on HEAD (Codex P1 on #116)."""
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho x > stray.txt\ngit add stray.txt\n", encoding="utf-8")
    hook.chmod(0o755)
    (root / "docs" / "note.md").write_text("changed\n", encoding="utf-8")
    head_before = _git(["rev-parse", "HEAD"], root).strip()

    with pytest.raises(RepairScopeViolation, match="stray.txt"):
        commit_changes("msg", root, allowed_paths=["docs/note.md"])

    assert _git(["rev-parse", "HEAD"], root).strip() == head_before


def test_a_non_ascii_path_inside_the_scope_commits(tmp_path: Path) -> None:
    """Committed paths are read NUL-separated, so git's quoting of a non-ASCII
    name does not turn an in-scope repair into a refusal (Codex P2 on #116)."""
    root = tmp_path / "repo"
    root.mkdir()
    _repo(root)
    name = "docs/café.md"
    (root / name).write_text("one\n", encoding="utf-8")
    _git(["add", name], root)
    _git(["commit", "-m", "add"], root)
    (root / name).write_text("two\n", encoding="utf-8")

    sha = commit_changes("msg", root, allowed_paths=[name])

    assert sha == _git(["rev-parse", "HEAD"], root).strip()
    shown = _git(["show", "--name-only", "-z", "--format=", "HEAD"], root)
    assert [p.strip("\n") for p in shown.split("\0") if p.strip("\n")] == [name]
