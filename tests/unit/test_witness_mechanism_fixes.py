"""Two PR Repair defects found by the CNV-11 witness review (#115).

1. A multi-line Copilot suggestion must keep its start line through ingest, or
   only the last line of the range is replaced (review comment 4882263079).
2. ``pr_repair run`` must answer and resolve the thread of a finding it fixed
   and pushed, through the existing ``ToolThreadResponder`` and nothing else
   (review comment 4882263122).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pr_repair.config import AppConfig
from pr_repair.pipeline.run_pipeline import _resolve_fixed_threads
from pr_repair.repair.patch_applier import apply_patch_instructions
from pr_repair.repair.patch_generator import generate_patch_instructions
from pr_repair.tools.copilot import CopilotAdapter
from pr_repair.types import (
    ExecutionMode,
    Finding,
    PRRef,
    RepairExecution,
    RepairPlan,
    Severity,
    SourceName,
    TierLevel,
)

SUGGESTION = "Collapse this:\n```suggestion\nnew two\nnew three\nnew four\n```"


def _pr() -> PRRef:
    return PRRef(
        repo_owner="owner",
        repo_name="repo",
        pr_number=7,
        title="t",
        head_branch="fix",
        base_branch="main",
        head_sha="sha",
        is_draft=False,
        author="dev",
        labels=[],
    )


def _thread(*, line: int, start_line: Any = None) -> dict[str, Any]:
    thread: dict[str, Any] = {
        "id": "PRRT_1",
        "isResolved": False,
        "path": "doc.md",
        "line": line,
        "comments": {
            "nodes": [
                {
                    "id": "PRRC_1",
                    "databaseId": 5001,
                    "body": SUGGESTION,
                    "author": {"login": "copilot-pull-request-reviewer[bot]"},
                    "url": "https://x",
                }
            ]
        },
    }
    if start_line is not None:
        thread["startLine"] = start_line
    return thread


# --- 1. multi-line suggestions -------------------------------------------------


def test_a_multi_line_suggestion_keeps_its_start_line() -> None:
    [item] = CopilotAdapter().to_payload_findings([_thread(line=4, start_line=2)])
    assert (item["line_start"], item["line_end"]) == (2, 4)
    assert item["_disposition"] == "autofix"


def test_a_single_line_suggestion_is_unchanged() -> None:
    [item] = CopilotAdapter().to_payload_findings([_thread(line=4)])
    assert (item["line_start"], item["line_end"]) == (4, 4)


def test_an_invalid_start_line_falls_back_to_the_anchor_line() -> None:
    for bad in (5, 0, "2"):
        [item] = CopilotAdapter().to_payload_findings([_thread(line=4, start_line=bad)])
        assert (item["line_start"], item["line_end"]) == (4, 4)


def test_a_multi_line_suggestion_replaces_the_whole_range(tmp_path: Path) -> None:
    (tmp_path / "doc.md").write_text("one\ntwo\nthree\nfour\nfive\n", encoding="utf-8")
    [item] = CopilotAdapter().to_payload_findings([_thread(line=4, start_line=2)])
    finding = _finding(
        finding_id="f",
        file_path="doc.md",
        line_start=item["line_start"],
        line_end=item["line_end"],
        replacement_text=item["replacement_text"],
    )
    instructions = generate_patch_instructions(_plan([finding]), tmp_path)

    apply_patch_instructions(instructions, tmp_path)

    assert (tmp_path / "doc.md").read_text(encoding="utf-8").splitlines() == [
        "one",
        "new two",
        "new three",
        "new four",
        "five",
    ]


# --- 2. thread resolution after a pushed repair --------------------------------


class _Connector:
    def __init__(self) -> None:
        self.replies: list[int] = []
        self.resolved: list[str] = []

    def reply_to_review_comment(
        self, owner: str, repo: str, pr: int, comment_id: int, body: str
    ) -> None:
        self.replies.append(comment_id)

    def resolve_review_thread(self, thread_id: str) -> None:
        self.resolved.append(thread_id)


def _finding(**overrides: Any) -> Finding:
    values: dict[str, Any] = {
        "finding_id": "f-1",
        "pr_number": 7,
        "source_name": SourceName.agent_review,
        "source_priority": 100,
        "severity": Severity.low,
        "category": "lint_failure",
        "message": "m",
        "file_path": "doc.md",
        "line_start": 2,
        "line_end": 2,
        "repairable": True,
        "confidence": 0.9,
        "fingerprint": "fp",
        "tier_impact": TierLevel.t1,
        "thread_id": "PRRT_1",
        "comment_id": 5001,
    }
    values.update(overrides)
    return Finding(**values)


def _plan(findings: list[Finding]) -> RepairPlan:
    return RepairPlan(
        plan_id="p",
        pr_ref=_pr(),
        targeted_findings=findings,
        target_files=sorted({f.file_path for f in findings if f.file_path}),
        target_tier=TierLevel.t1,
        protected_paths_touched=False,
        verification_command=["true"],
        risk_level="low",
        approval_required=False,
        executable=True,
        execution_mode=ExecutionMode.repair_verify_and_push,
        rationale="r",
    )


def _execution(status: str, push_result: str | None, applied: list[str]) -> RepairExecution:
    return RepairExecution(
        execution_id="e",
        pr_ref=_pr(),
        plan_id="p",
        mode=ExecutionMode.repair_verify_and_push,
        status=status,
        push_result=push_result,
        applied_finding_ids=applied,
    )


def _config(*, post_comment: bool = True) -> AppConfig:
    return AppConfig(
        github_token="t",
        github_repository="owner/repo",
        mode=ExecutionMode.repair_verify_and_push,
        allow_push=True,
        post_comment=post_comment,
    )


def test_a_pushed_repair_resolves_the_thread_of_each_applied_finding() -> None:
    fixed = _finding()
    other = _finding(finding_id="f-2", thread_id="PRRT_2", comment_id=5002)
    connector = _Connector()

    _resolve_fixed_threads(
        _config(),
        _pr(),
        _plan([fixed, other]),
        _execution("completed", "pushed:abc123", ["f-1"]),
        connector,
    )

    assert connector.replies == [5001]
    assert connector.resolved == ["PRRT_1"]


def test_a_failed_refused_or_unpushed_repair_touches_no_thread() -> None:
    cases = [
        _execution("rolled_back_verification_failed", None, []),
        _execution("approval_required", None, []),
        _execution("completed", None, ["f-1"]),  # verified but not pushed
        _execution("no_applicable_instructions", None, []),
    ]
    for execution in cases:
        connector = _Connector()
        _resolve_fixed_threads(_config(), _pr(), _plan([_finding()]), execution, connector)
        assert (connector.replies, connector.resolved) == ([], []), execution.status


class _FlakyConnector(_Connector):
    """Rejects the first reply, as GitHub does for a deleted comment."""

    def reply_to_review_comment(
        self, owner: str, repo: str, pr: int, comment_id: int, body: str
    ) -> None:
        if comment_id == 5001:
            raise RuntimeError("422: comment not found")
        super().reply_to_review_comment(owner, repo, pr, comment_id, body)


def test_a_failed_thread_response_neither_raises_nor_stops_the_others() -> None:
    first = _finding()
    second = _finding(finding_id="f-2", thread_id="PRRT_2", comment_id=5002)
    connector = _FlakyConnector()

    _resolve_fixed_threads(
        _config(),
        _pr(),
        _plan([first, second]),
        _execution("completed", "pushed:abc123", ["f-1", "f-2"]),
        connector,
    )

    assert connector.replies == [5002]
    assert connector.resolved == ["PRRT_2"]


def test_the_responder_gate_still_holds_when_comments_are_off() -> None:
    connector = _Connector()
    _resolve_fixed_threads(
        _config(post_comment=False),
        _pr(),
        _plan([_finding()]),
        _execution("completed", "pushed:abc123", ["f-1"]),
        connector,
    )
    assert (connector.replies, connector.resolved) == ([], [])
