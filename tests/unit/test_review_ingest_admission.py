"""Ingest admission of review-tool reviews (lane D, Option A).

A review reaches the pipeline only when GitHub itself identifies its author as
an app account (``user.type == "Bot"`` and the reserved ``[bot]`` login
suffix) and that app is an *enabled* review tool. The event shape below is the
one GitHub sends for a Copilot review: ``state: "commented"``, author
``copilot-pull-request-reviewer[bot]`` of type ``Bot``.
"""

from __future__ import annotations

from typing import Any

import pytest

from pr_repair import review_ingest
from pr_repair.review_ingest import ReviewSkipped, collect_payload
from pr_repair.server.github_webhook import detect_tool

COPILOT = {"login": "copilot-pull-request-reviewer[bot]", "type": "Bot", "id": 175728472}


class _Conn:
    """Serves one unresolved Copilot thread; matches GitHubConnector's reads."""

    def get_review_threads(self, owner: str, repo: str, pr: int) -> list[dict[str, Any]]:
        return [
            {
                "id": "PRRT_1",
                "isResolved": False,
                "path": "engine.py",
                "line": 2,
                "comments": {
                    "nodes": [
                        {
                            "id": "PRRC_1",
                            "databaseId": 5001,
                            "body": "Guard the payload type before calling .get().",
                            "author": {"login": "copilot-pull-request-reviewer"},
                            "url": "https://x",
                        }
                    ]
                },
            }
        ]


def _event(user: dict[str, Any], state: str = "commented") -> dict[str, Any]:
    return {
        "action": "submitted",
        "repository": {"name": "repo", "owner": {"login": "owner"}, "full_name": "owner/repo"},
        "review": {"id": 1, "state": state, "user": user},
        "pull_request": {
            "number": 7,
            "title": "Add feature",
            "draft": False,
            "labels": [],
            "head": {"ref": "fix", "sha": "abc123"},
            "base": {"ref": "main"},
            "user": {"login": "dev"},
        },
    }


def test_genuine_copilot_commented_review_produces_a_payload() -> None:
    payload = collect_payload(_event(COPILOT), _Conn(), enabled={"copilot"})
    assert payload["pr"]["pr_number"] == 7
    assert [f["finding_id"] for f in payload["manual_review_required"]] == ["copilot-5001"]
    review_ingest._validate_payload(payload)


@pytest.mark.parametrize(
    "user",
    [
        # A person whose login merely contains a tool name.
        {"login": "copilot-fan", "type": "User"},
        {"login": "copilot-fan"},
        # A '[bot]' login that GitHub does not report as an app account.
        {"login": "copilot-pull-request-reviewer[bot]", "type": "User"},
    ],
)
def test_unauthenticated_reviewer_is_refused_at_ingest(user: dict[str, Any]) -> None:
    assert detect_tool("pull_request_review", _event(user)) is None
    with pytest.raises(ReviewSkipped):
        collect_payload(_event(user), _Conn(), enabled={"copilot"})


@pytest.mark.parametrize(
    "user",
    [
        {"login": "chatgpt-codex-connector[bot]", "type": "Bot"},  # not a review tool
        {"login": "unrelated-copilot-helper[bot]", "type": "Bot"},  # lookalike app
        {"login": "coderabbitai[bot]", "type": "Bot"},  # a tool, but not enabled
    ],
)
def test_non_enabled_app_reviewer_is_refused_at_ingest(user: dict[str, Any]) -> None:
    with pytest.raises(ReviewSkipped):
        collect_payload(_event(user), _Conn(), enabled={"copilot"})


def test_human_review_stays_skipped_at_ingest() -> None:
    human = {"login": "cryptoxdog", "type": "User"}
    with pytest.raises(ReviewSkipped):
        collect_payload(_event(human, state="changes_requested"), _Conn(), enabled={"copilot"})


@pytest.mark.parametrize(
    ("login", "tool"),
    [
        ("copilot-pull-request-reviewer[bot]", "copilot"),
        ("coderabbitai[bot]", "coderabbit"),
        ("sonarcloud[bot]", "sonarcloud"),
        ("sonarqubecloud[bot]", "sonarcloud"),
    ],
)
def test_each_tool_is_attributed_from_its_own_app_login(login: str, tool: str) -> None:
    assert detect_tool("pull_request_review", _event({"login": login, "type": "Bot"})) == tool


def test_retired_gitguardian_review_is_not_attributed() -> None:
    gitguardian = {"login": "gitguardian[bot]", "type": "Bot"}
    assert detect_tool("pull_request_review", _event(gitguardian)) is None


def test_lookalike_app_is_not_attributed_to_a_tool() -> None:
    lookalike = {"login": "unrelated-copilot-helper[bot]", "type": "Bot"}
    assert detect_tool("pull_request_review", _event(lookalike)) is None


# Copilot's pull_request_review webhook identity (run 48414253325,
# review 6269940402): login "Copilot", type Bot, account id 175728472.
COPILOT_WEBHOOK = {"login": "Copilot", "type": "Bot", "id": 175728472}


def test_copilot_webhook_identity_is_attributed_and_produces_a_payload() -> None:
    assert detect_tool("pull_request_review", _event(COPILOT_WEBHOOK)) == "copilot"
    payload = collect_payload(_event(COPILOT_WEBHOOK), _Conn(), enabled={"copilot"})
    assert [f["finding_id"] for f in payload["manual_review_required"]] == ["copilot-5001"]


@pytest.mark.parametrize(
    "user",
    [
        {"login": "Copilot", "type": "Bot", "id": 1},
        {"login": "Copilot", "type": "User", "id": 175728472},
        {"login": "Copilot", "type": "Bot"},
        {"login": "Copilot"},
    ],
)
def test_copilot_short_login_without_copilots_account_is_refused(user: dict[str, Any]) -> None:
    assert detect_tool("pull_request_review", _event(user)) is None
