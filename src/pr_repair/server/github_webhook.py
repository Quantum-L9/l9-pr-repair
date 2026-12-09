# --- L9_META ---
# l9_schema: 1
# origin: pr_repair_pipeline
# engine: pr_repair
# layer: [server, orchestration]
# tags: [github, webhook, signature, events]
# owner: platform
# status: active
# --- /L9_META ---

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any, Literal, cast

SUPPORTED_ACTIONS: dict[str, set[str]] = {
    "pull_request": {"opened", "synchronize"},
    "pull_request_review": {"submitted"},
    "check_suite": {"completed"},
    "check_run": {"completed"},
    "workflow_run": {"completed"},
}


@dataclass(frozen=True)
class NormalizedPREvent:
    event_name: str
    action: str
    trigger: Literal["pr_changed", "review_completed", "ci_completed", "ignored"]
    repo_full_name: str | None
    pr_number: int | None
    head_sha: str | None
    payload: dict[str, Any]
    # Originating review tool, when the event can be attributed to one (Copilot,
    # CodeRabbit, SonarCloud, GitGuardian). None for generic/unknown sources.
    tool: str | None = None

    @property
    def supported(self) -> bool:
        return (
            self.trigger != "ignored"
            and self.repo_full_name is not None
            and self.pr_number is not None
        )


# Substring -> canonical tool name, matched against review author logins and
# check/app slugs. Ordered longest-first is unnecessary since keys are disjoint.
_TOOL_SIGNATURES: tuple[tuple[str, str], ...] = (
    ("copilot", "copilot"),
    ("coderabbit", "coderabbit"),
    ("sonar", "sonarcloud"),
    ("gitguardian", "gitguardian"),
    ("ggshield", "gitguardian"),
)

# Exact GitHub App logins of the review tools, for review attribution. A review
# is attributed only to one of these accounts: an app login unique to the tool
# (GitHub App slugs are globally unique), not any app whose name contains a
# tool's name (e.g. "unrelated-copilot-helper[bot]"). The workflow job guard in
# .github/workflows/pr-repair.yml admits the same logins.
_REVIEW_APP_LOGINS: dict[str, str] = {
    "copilot-pull-request-reviewer[bot]": "copilot",
    "coderabbitai[bot]": "coderabbit",
    "sonarcloud[bot]": "sonarcloud",
    "sonarqubecloud[bot]": "sonarcloud",
    "gitguardian[bot]": "gitguardian",
}

# Copilot code review is one GitHub account (id 175728472, type "Bot") that
# GitHub names differently per surface: the REST reviews endpoint returns
# "copilot-pull-request-reviewer[bot]", while the pull_request_review webhook,
# the issue timeline and review comments return "Copilot". The short form
# carries no "[bot]" suffix, so it is admitted only together with that
# immutable account id and type "Bot".
_COPILOT_ACCOUNT_ID = 175728472
_COPILOT_SHORT_LOGIN = "copilot"


def detect_tool(event_name: str, payload: dict[str, Any]) -> str | None:
    """Attribute an event to its originating review tool, if recognizable.

    Reads review author logins (pull_request_review) and check/workflow names +
    app slugs (check_run/check_suite/workflow_run). Returns a canonical tool name
    or None when the source is generic/unknown.
    """
    review = payload.get("review")
    if isinstance(review, dict) and _is_copilot_short_identity(review.get("user")):
        return "copilot"
    if isinstance(review, dict) and _is_github_app_account(review.get("user")):
        # A review is attributed to a tool only when GitHub itself identifies
        # the author as an app account AND that account is the tool's own app.
        # A person's login that contains a tool name (e.g. "copilot-fan"), or
        # another app whose name does, is not the tool.
        tool = _REVIEW_APP_LOGINS.get(_login(review.get("user")).lower())
        if tool is not None:
            return tool
    candidates: list[str] = []
    for key in ("check_run", "check_suite", "workflow_run"):
        node = payload.get(key)
        if isinstance(node, dict):
            candidates.append(str(node.get("name", "")))
            app = node.get("app")
            if isinstance(app, dict):
                candidates.append(str(app.get("slug", "")))
    haystack = " ".join(c for c in candidates if c).lower()
    for needle, canonical in _TOOL_SIGNATURES:
        if needle in haystack:
            return canonical
    return None


def _login(user: Any) -> str:
    return str(user.get("login", "")) if isinstance(user, dict) else ""


def _is_github_app_account(user: Any) -> bool:
    """True when GitHub's own identity marks ``user`` as an app (bot) account.

    GitHub reserves the ``[bot]`` login suffix for GitHub Apps (a user login
    cannot contain brackets), and the event's ``user.type`` is ``"Bot"`` for
    them. Both are GitHub-asserted, not reviewer-chosen. ``type``, when the
    payload carries it, must agree.
    """
    if not isinstance(user, dict):
        return False
    if not _login(user).lower().endswith("[bot]"):
        return False
    account_type = user.get("type")
    return account_type is None or account_type == "Bot"


def _is_copilot_short_identity(user: Any) -> bool:
    """True for Copilot's webhook identity: login "Copilot", type Bot, its account id."""
    return (
        isinstance(user, dict)
        and _login(user).lower() == _COPILOT_SHORT_LOGIN
        and user.get("type") == "Bot"
        and user.get("id") == _COPILOT_ACCOUNT_ID
    )


class WebhookSignatureError(ValueError):
    pass


def verify_github_signature(raw_body: bytes, signature_header: str | None, secret: str) -> bool:
    if not secret:
        raise WebhookSignatureError("webhook secret is required")
    if not signature_header or not signature_header.startswith("sha256="):
        raise WebhookSignatureError("missing or unsupported GitHub signature")
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header):
        raise WebhookSignatureError("invalid GitHub webhook signature")
    return True


def parse_github_webhook(
    *,
    raw_body: bytes,
    headers: dict[str, str],
    secret: str,
) -> NormalizedPREvent:
    verify_github_signature(raw_body, _header(headers, "X-Hub-Signature-256"), secret)
    event_name = _header(headers, "X-GitHub-Event") or ""
    payload = json.loads(raw_body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("GitHub webhook payload must be a JSON object")
    action = str(payload.get("action", ""))
    if action not in SUPPORTED_ACTIONS.get(event_name, set()):
        return NormalizedPREvent(event_name, action, "ignored", None, None, None, payload)
    repo_full_name = _repo_full_name(payload)
    pr_number, head_sha = _pr_ref(event_name, payload)
    trigger: Literal["pr_changed", "review_completed", "ci_completed", "ignored"] = "ignored"
    if event_name == "pull_request":
        trigger = "pr_changed"
    elif event_name == "pull_request_review":
        trigger = "review_completed"
    elif event_name in {"check_suite", "check_run", "workflow_run"}:
        trigger = "ci_completed"
    tool = detect_tool(event_name, payload)
    return NormalizedPREvent(
        event_name, action, trigger, repo_full_name, pr_number, head_sha, payload, tool
    )


def _header(headers: dict[str, str], name: str) -> str | None:
    lower = name.lower()
    for key, value in headers.items():
        if key.lower() == lower:
            return value
    return None


def _repo_full_name(payload: dict[str, Any]) -> str | None:
    repo = payload.get("repository")
    if isinstance(repo, dict) and isinstance(repo.get("full_name"), str):
        return cast(str, repo["full_name"])
    return None


def _pr_ref(event_name: str, payload: dict[str, Any]) -> tuple[int | None, str | None]:
    if event_name in {"pull_request", "pull_request_review"}:
        pr = payload.get("pull_request")
        if not isinstance(pr, dict):
            return None, None
        head_raw = pr.get("head")
        head: dict[str, Any] = head_raw if isinstance(head_raw, dict) else {}
        number = pr.get("number")
        return int(number) if isinstance(number, int) else None, str(head.get("sha")) if head.get(
            "sha"
        ) else None
    prs = payload.get("pull_requests")
    if isinstance(prs, list) and prs and isinstance(prs[0], dict):
        pr = prs[0]
        number = pr.get("number")
        head_raw = pr.get("head")
        head = head_raw if isinstance(head_raw, dict) else {}
        return int(number) if isinstance(number, int) else None, str(head.get("sha")) if head.get(
            "sha"
        ) else None
    workflow = payload.get("workflow_run")
    if isinstance(workflow, dict):
        prs = workflow.get("pull_requests")
        if isinstance(prs, list) and prs and isinstance(prs[0], dict):
            number = prs[0].get("number")
            head_sha = workflow.get("head_sha")
            return int(number) if isinstance(number, int) else None, str(
                head_sha
            ) if head_sha else None
    return None, None
