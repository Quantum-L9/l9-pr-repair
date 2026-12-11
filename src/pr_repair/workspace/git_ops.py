# --- L9_META ---
# l9_schema: 1
# origin: pr_repair_pipeline
# engine: pr_repair
# layer: [workspace]
# tags: [git, branch, rollback]
# owner: platform
# status: active
# --- /L9_META ---

from __future__ import annotations

import subprocess
from pathlib import Path
from uuid import uuid4

from pr_repair.types import PRRef


def checkout_pr_branch(pr: PRRef, repo_root: Path | None = None) -> None:
    """
    Checkout the PR head branch without altering remote refs.
    """
    root = repo_root or Path.cwd()
    _run_git(["checkout", pr.head_branch], root)


def create_backup_ref(pr: PRRef, repo_root: Path | None = None) -> str:
    """
    Create a lightweight backup branch pointing at current HEAD for rollback.
    """
    root = repo_root or Path.cwd()
    ref_name = f"pr-repair-backup/pr-{pr.pr_number}-{uuid4().hex[:8]}"
    _run_git(["branch", ref_name, "HEAD"], root)
    return ref_name


class RepairScopeViolation(ValueError):
    """A repair changed, or would commit, a path outside its declared mutation scope."""


def changed_paths(repo_root: Path | None = None) -> list[str]:
    """Every repo-relative path that differs from HEAD, untracked files included.

    Read with ``--porcelain -z`` so a path is never quoted or truncated; a
    rename or copy contributes both its new and its original path.
    """
    root = repo_root or Path.cwd()
    out = _run_git(["status", "--porcelain", "-z", "--untracked-files=all"], root).stdout
    entries = out.split("\0")
    paths: list[str] = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC" or entry[1] in "RC":
            if index < len(entries) and entries[index]:
                paths.append(entries[index])
            index += 1
    return sorted(set(paths))


def commit_changes(message: str, repo_root: Path | None, *, allowed_paths: list[str]) -> str:
    """Commit the repair, refusing anything outside ``allowed_paths``.

    ``allowed_paths`` is the repair's declared mutation scope (its plan's
    target files, admitted under the write ceiling). Fail closed: an empty
    scope, or any changed path outside it, raises :class:`RepairScopeViolation`
    before anything is staged, so nothing outside the scope can be committed or
    pushed. Only the scoped paths are staged. The commit is re-checked; if it
    still carries an out-of-scope path (a commit hook staged one), it is taken
    back off HEAD before the refusal. Returns the new commit SHA.
    """
    root = repo_root or Path.cwd()
    allowed = {path for path in allowed_paths if path}
    if not allowed:
        msg = "refusing to commit a repair with an empty mutation scope"
        raise RepairScopeViolation(msg)
    outside = [path for path in changed_paths(root) if path not in allowed]
    if outside:
        msg = f"repair changed paths outside its mutation scope: {', '.join(outside)}"
        raise RepairScopeViolation(msg)
    head_before = _run_git(["rev-parse", "HEAD"], root).stdout.strip()
    _run_git(["add", "-A", "--", *sorted(allowed)], root)
    _run_git(["commit", "-m", message], root)
    # -z: paths unquoted and NUL-separated, so a non-ASCII name matches its scope entry.
    shown = _run_git(["show", "--name-only", "-z", "--format=", "HEAD"], root).stdout
    committed = [path.strip("\n") for path in shown.split("\0")]
    stray = [path for path in committed if path and path not in allowed]
    if stray:
        # Something (e.g. a commit hook) put an out-of-scope path into the commit.
        # Take the commit back off HEAD before refusing, so the rejected content
        # can never be pushed whatever rollback the caller runs.
        _run_git(["reset", "--soft", head_before], root)
        msg = f"commit carries paths outside its mutation scope: {', '.join(stray)}"
        raise RepairScopeViolation(msg)
    result = _run_git(["rev-parse", "HEAD"], root)
    return result.stdout.strip()


def push_changes(branch: str, repo_root: Path | None = None) -> None:
    """
    Push to origin without force. Deploy-safe by default.
    """
    root = repo_root or Path.cwd()
    _run_git(["push", "origin", branch], root)


def rollback_to_backup(ref_name: str, repo_root: Path | None = None) -> None:
    """
    Hard-reset working tree to the backup ref and remove untracked debris.

    Verification failure must leave a perfectly clean tree: ``reset --hard``
    restores tracked files to the backup state, and ``git clean -fd`` removes any
    untracked files a bad patch created. No broken code can survive to be pushed.
    """
    root = repo_root or Path.cwd()
    _run_git(["reset", "--hard", ref_name], root)
    clean_worktree(root)


def clean_worktree(repo_root: Path | None = None) -> None:
    """Remove untracked files and directories from the working tree."""
    root = repo_root or Path.cwd()
    _run_git(["clean", "-fd"], root)


def snapshot_worktree(repo_root: Path | None = None) -> str | None:
    """Capture the current tracked working-tree state as a commit, without touching it.

    Returns the snapshot commit sha, or None when ``git stash create`` captures
    nothing. NOTE: ``git stash create`` does not include *untracked* files, so a
    tree whose only changes are untracked also yields None -- and those files are
    then removed by the ``git clean -fd`` in ``restore_worktree``. Callers that need
    pre-existing changes preserved across rollback must have them tracked first (the
    autofix lane modifies tracked files, so its changes are captured).
    """
    root = repo_root or Path.cwd()
    sha = _run_git(["stash", "create"], root).stdout.strip()
    return sha or None


def restore_worktree(snapshot: str | None, repo_root: Path | None = None) -> None:
    """Restore the working tree to a prior snapshot, dropping any newer changes.

    Resets tracked files to HEAD, removes untracked debris, then re-applies the
    snapshot's tracked modifications (if any). A None snapshot restores a clean HEAD.
    """
    root = repo_root or Path.cwd()
    _run_git(["reset", "--hard", "HEAD"], root)
    _run_git(["clean", "-fd"], root)
    if snapshot:
        # --index restores the staged/index state too; `git stash create` captures
        # both working tree and index, so without it any pre-existing staged
        # changes from a prior lane would be silently dropped after rollback.
        _run_git(["stash", "apply", "--index", snapshot], root)


def _run_git(args: list[str], repo_root: Path) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        msg = f"git {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}"
        raise ValueError(msg)
    return result
