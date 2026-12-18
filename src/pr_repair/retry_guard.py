"""One durable claim per effective edit. A crash leaves the claim closed."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pr_repair.types import PRRef


def digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def state_root(workspace: Path) -> Path:
    configured = os.environ.get("L9_REPAIR_STATE_DIR")
    root = Path(configured) if configured is not None else Path.home() / ".local/state/l9-repairs"
    if not root.is_absolute() or root.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("repair state must be an absolute path outside the worktree")
    return root


def claim(directory: Path, scope: object, edits: list[object]) -> bool:
    if not edits:
        raise ValueError("empty repair identity")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    identity = digest(["edit-v1", scope, sorted({digest(edit) for edit in edits})])
    # Exclusive creation is the decision, never a check followed by a write.
    try:
        fd = os.open(directory / identity, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    parent = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)
    return True


@contextmanager
def exclusive(directory: Path, scope: object) -> Iterator[None]:
    import fcntl

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory / (digest(scope) + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def reserve_instructions(root: Path, pr: PRRef, instructions: list[dict[str, object]]) -> bool:
    """Claim the effective edits, or return False for a repeated edit.

    The instructions are first replayed in memory exactly as the patch applier
    applies them, in order, against the current files. If the applier would
    refuse any of them (malformed, out of range, stale guard, missing file or a
    path outside the root), nothing is claimed and the applier refuses it with
    its own error. Only an attempt that would really write spends a claim.
    """
    # Only the exact guard and effective replacement carry evidence. Line
    # offsets, review text, IDs and the identity of the generator do not.
    files: dict[Path, list[str]] = {}
    edits: list[object] = []
    for item in instructions:
        edit = _effective_edit(root, item, files)
        if edit is None:
            return True
        if edit:
            edits.append(edit)
    scope = (pr.repo_full_name.casefold(), pr.pr_number)
    return bool(edits) and claim(state_root(root) / "pr-executor", scope, edits)


def _effective_edit(
    root: Path, item: dict[str, object], files: dict[Path, list[str]]
) -> tuple[object, ...] | None:
    """Replay one instruction in memory; None when the applier would refuse it."""
    file_path = item.get("file_path")
    replacement = item.get("replacement")
    if not isinstance(file_path, str) or not file_path or not isinstance(replacement, str):
        return None
    if item.get("op") == "replace_line":
        start = end = item.get("line_number")
        expected = item.get("expected")
        guard: object = [expected] if isinstance(expected, str) else None
    elif item.get("op") == "replace_range":
        start, end = item.get("line_start"), item.get("line_end")
        guard = item.get("expected_block")
    else:
        return None
    if (
        not isinstance(start, int)
        or not isinstance(end, int)
        or isinstance(start, bool)
        or isinstance(end, bool)
        or start < 1
        or end < start
        or not isinstance(guard, list)
        or not all(isinstance(line, str) for line in guard)
    ):
        return None
    base = root.resolve()
    target = (base / file_path).resolve()
    if target != base and base not in target.parents:
        return None
    if target not in files:
        if not target.is_file():
            return None
        try:
            files[target] = target.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            return None
    lines = files[target]
    if end > len(lines) or lines[start - 1 : end] != guard:
        return None
    after_lines = [replacement] if item.get("op") == "replace_line" else replacement.split("\n")
    lines[start - 1 : end] = after_lines
    before = list(guard)
    after = replacement.split("\n")
    while before and after and before[-1] == after[-1]:
        before.pop()
        after.pop()
    index = 0
    while index < min(len(before), len(after)) and before[index] == after[index]:
        index += 1
    if not (before[index:] or after[index:]):
        return ()
    return (target.relative_to(base).as_posix(), before[index:], after[index:])
