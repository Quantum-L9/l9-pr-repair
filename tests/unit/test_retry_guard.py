"""Retry guard: one durable claim per effective edit; refused attempts spend none."""

from __future__ import annotations

from pathlib import Path

import pytest

from pr_repair.repair.patch_applier import apply_patch_instructions
from pr_repair.retry_guard import reserve_instructions, state_root
from pr_repair.types import PRRef

PR = PRRef(
    repo_owner="owner",
    repo_name="example",
    pr_number=4,
    title="t",
    head_branch="topic",
    base_branch="main",
    head_sha="head",
    is_draft=False,
    author="fixture",
)


def _range(replacement: str, **over: object) -> dict[str, object]:
    item: dict[str, object] = {
        "op": "replace_range",
        "file_path": "f.py",
        "line_start": 1,
        "line_end": 1,
        "expected_block": ["OLD"],
        "replacement": replacement,
    }
    item.update(over)
    return item


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "f.py").write_text("OLD\nKEEP\n", encoding="utf-8")
    return root


def test_the_same_edit_is_claimed_once(repo: Path) -> None:
    assert reserve_instructions(repo, PR, [_range("NEW")])
    # The same effective edit, written as a two-line range, is the same claim.
    assert not reserve_instructions(
        repo, PR, [_range("NEW\nKEEP", line_end=2, expected_block=["OLD", "KEEP"])]
    )
    assert reserve_instructions(repo, PR, [_range("OTHER")])


@pytest.mark.parametrize(
    "refused",
    [
        {"expected_block": None},
        {"op": "delete"},
        {"file_path": "../escape.py"},
        {"file_path": "missing.py"},
        {"replacement": None},
        {"line_start": 0},
        {"line_start": 2, "line_end": 1},
        {"line_end": 9},
        {"expected_block": ["STALE"]},
    ],
)
def test_an_attempt_the_applier_refuses_spends_no_claim(
    repo: Path, refused: dict[str, object]
) -> None:
    bad = {**_range("NEW"), **refused}
    if refused.get("expected_block", ...) is None:
        del bad["expected_block"]
    # The applier really does refuse it, and writes nothing.
    with pytest.raises((ValueError, TypeError)):
        apply_patch_instructions([bad], repo)
    assert (repo / "f.py").read_text(encoding="utf-8") == "OLD\nKEEP\n"
    # Refused alongside a valid edit: nothing is claimed for either.
    assert reserve_instructions(repo, PR, [_range("NEW"), bad])
    assert reserve_instructions(repo, PR, [_range("NEW")])
    assert not reserve_instructions(repo, PR, [_range("NEW")])


def test_a_stale_guard_spends_no_claim_once_the_file_catches_up(repo: Path) -> None:
    stale = _range("NEW", expected_block=["ACTUAL"])
    assert reserve_instructions(repo, PR, [stale])
    (repo / "f.py").write_text("ACTUAL\n", encoding="utf-8")
    assert reserve_instructions(repo, PR, [stale])
    assert not reserve_instructions(repo, PR, [stale])


def test_instructions_are_replayed_in_order_like_the_applier(repo: Path) -> None:
    # The second instruction is valid only after the first has been applied.
    first = _range("A\nB")
    second = _range("C", line_start=2, line_end=2, expected_block=["B"])
    assert reserve_instructions(repo, PR, [first, second])
    apply_patch_instructions([first, second], repo)
    assert (repo / "f.py").read_text(encoding="utf-8") == "A\nC\nKEEP\n"


def test_state_inside_the_worktree_is_refused(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("L9_REPAIR_STATE_DIR", str(repo / "state"))
    with pytest.raises(ValueError, match="outside the worktree"):
        state_root(repo)
