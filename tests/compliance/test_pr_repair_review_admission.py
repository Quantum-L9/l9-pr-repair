"""The PR Repair job's ``if:`` admits exactly the reviews it should (lane D, Option A).

The test evaluates the workflow's own job-level expression, not a copy of it.
A small evaluator covers the GitHub Actions expression subset the guard uses:
string and integer literals, context paths, ``&&``, ``||``, ``!``, ``==``, ``!=``,
parentheses, and ``contains``/``endsWith``/``startsWith``. As in Actions,
string comparison and the string functions ignore case, a missing context value
is null, and ``||`` returns its first truthy operand.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "pr-repair.yml"

_TOKEN = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<op>&&|\|\||==|!=|!|\(|\)|,)"
    r"|(?P<num>\d+)|(?P<ident>[A-Za-z_][A-Za-z0-9_.\-]*))"
)
_FUNCTIONS = {"contains": "_contains", "endsWith": "_ends_with", "startsWith": "_starts_with"}


def _fold(value: Any) -> Any:
    return value.lower() if isinstance(value, str) else value


class _Value:
    """An Actions value: case-insensitive string equality, null-safe."""

    def __init__(self, raw: Any) -> None:
        self.raw = raw

    def __eq__(self, other: object) -> bool:
        other_raw = other.raw if isinstance(other, _Value) else other
        return bool(_fold(self.raw) == _fold(other_raw))

    def __ne__(self, other: object) -> bool:
        return not self.__eq__(other)

    def __bool__(self) -> bool:
        return bool(self.raw)

    __hash__ = None  # type: ignore[assignment]


def _translate(expression: str) -> str:
    out: list[str] = []
    pos = 0
    text = expression.strip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match is None or match.end() == pos:
            raise ValueError(f"unsupported expression syntax at: {text[pos:]!r}")
        pos = match.end()
        if match.group("str") is not None:
            out.append(f"_Value({match.group('str')[1:-1].replace(chr(39) * 2, chr(39))!r})")
        elif match.group("num") is not None:
            out.append(f"_Value({int(match.group('num'))})")
        elif match.group("op") is not None:
            op = match.group("op")
            out.append({"&&": " and ", "||": " or ", "!": " not "}.get(op, f" {op} "))
        else:
            name = match.group("ident")
            following = text[pos:].lstrip()
            if following.startswith("("):
                if name not in _FUNCTIONS:
                    raise ValueError(f"unsupported function {name!r}")
                out.append(_FUNCTIONS[name])
            else:
                out.append(f"_ctx({name!r})")
    return "".join(out)


def _evaluate(expression: str, contexts: dict[str, Any]) -> bool:
    def _ctx(path: str) -> _Value:
        node: Any = contexts
        for part in path.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        return _Value(node)

    def _text(value: _Value) -> str:
        return "" if value.raw is None else str(value.raw).lower()

    namespace = {
        "_Value": _Value,
        "_ctx": _ctx,
        "_contains": lambda hay, needle: _text(needle) in _text(hay),
        "_ends_with": lambda hay, suffix: _text(hay).endswith(_text(suffix)),
        "_starts_with": lambda hay, prefix: _text(hay).startswith(_text(prefix)),
    }
    return bool(eval(_translate(expression), {"__builtins__": {}}, namespace))


def _job_if() -> str:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return str(workflow["jobs"]["actuate"]["if"])


COPILOT = {"login": "copilot-pull-request-reviewer[bot]", "type": "Bot"}
CODERABBIT = {"login": "coderabbitai[bot]", "type": "Bot"}
CODEX = {"login": "chatgpt-codex-connector[bot]", "type": "Bot"}
HUMAN = {"login": "cryptoxdog", "type": "User"}
LOOKALIKE = {"login": "copilot-fan", "type": "User"}


def _contexts(
    user: dict[str, Any],
    state: str = "commented",
    variables: dict[str, str] | None = None,
    head_repo: str = "Quantum-L9/l9-pr-repair",
) -> dict[str, Any]:
    return {
        "vars": {"PR_REPAIR_ENABLED": "true", **(variables or {})},
        "github": {
            "repository": "Quantum-L9/l9-pr-repair",
            "event": {
                "review": {"state": state, "user": user},
                "pull_request": {"head": {"repo": {"full_name": head_repo}}},
            },
        },
    }


def test_genuine_copilot_commented_review_starts_the_job() -> None:
    assert _evaluate(_job_if(), _contexts(COPILOT)) is True


# The identity GitHub actually sends in the pull_request_review webhook for a
# Copilot review (run 48414253325, review 6269940402): login "Copilot", no
# "[bot]" suffix, account id 175728472, type Bot.
COPILOT_WEBHOOK = {"login": "Copilot", "type": "Bot", "id": 175728472}


def test_copilot_webhook_identity_starts_the_job() -> None:
    assert _evaluate(_job_if(), _contexts(COPILOT_WEBHOOK)) is True


@pytest.mark.parametrize(
    "user",
    [
        {"login": "Copilot", "type": "Bot", "id": 1},  # another account named Copilot
        {"login": "Copilot", "type": "User", "id": 175728472},  # not typed Bot
        {"login": "Copilot", "type": "Bot"},  # no account id to match
    ],
)
def test_copilot_short_login_needs_copilots_account(user: dict[str, Any]) -> None:
    assert _evaluate(_job_if(), _contexts(user)) is False


@pytest.mark.parametrize(
    ("user", "variable"),
    [
        (CODERABBIT, "PR_REPAIR_TOOL_CODERABBIT"),
        ({"login": "sonarqubecloud[bot]", "type": "Bot"}, "PR_REPAIR_TOOL_SONARCLOUD"),
        ({"login": "sonarcloud[bot]", "type": "Bot"}, "PR_REPAIR_TOOL_SONARCLOUD"),
    ],
)
def test_opted_in_tool_commented_review_starts_the_job(user: dict[str, Any], variable: str) -> None:
    assert _evaluate(_job_if(), _contexts(user, variables={variable: "1"})) is True
    assert _evaluate(_job_if(), _contexts(user)) is False, "off unless its variable is '1'"


def test_retired_gitguardian_review_never_starts_the_job() -> None:
    # GitGuardian is retired (Core's gitleaks check owns secrets): no variable admits it.
    gitguardian = {"login": "gitguardian[bot]", "type": "Bot"}
    variables = {"PR_REPAIR_TOOL_GITGUARDIAN": "1"}
    assert _evaluate(_job_if(), _contexts(gitguardian, variables=variables)) is False


@pytest.mark.parametrize(
    ("label", "contexts"),
    [
        ("human commented review", _contexts(HUMAN)),
        ("human whose login contains a tool name", _contexts(LOOKALIKE)),
        (
            "'[bot]' login GitHub does not type as Bot",
            _contexts({"login": "copilot-pull-request-reviewer[bot]", "type": "User"}),
        ),
        ("app that is not a review tool", _contexts(CODEX)),
        (
            "app whose name merely contains a tool name",
            _contexts({"login": "unrelated-copilot-helper[bot]", "type": "Bot"}),
        ),
        ("review tool whose variable is off by default", _contexts(CODERABBIT)),
        (
            "Copilot explicitly disabled",
            _contexts(COPILOT, variables={"PR_REPAIR_TOOL_COPILOT": "0"}),
        ),
        (
            "master switch off",
            _contexts(COPILOT, variables={"PR_REPAIR_ENABLED": "false"}),
        ),
        ("fork PR", _contexts(COPILOT, head_repo="someone/fork")),
    ],
)
def test_job_refuses(label: str, contexts: dict[str, Any]) -> None:
    assert _evaluate(_job_if(), contexts) is False, label


@pytest.mark.parametrize("state", ["approved", "changes_requested"])
def test_non_commented_reviews_keep_their_existing_admission(state: str) -> None:
    # Unchanged contract: an approve/request-changes review starts the job; the
    # ingest step then decides whether it is attributable to an enabled tool.
    assert _evaluate(_job_if(), _contexts(HUMAN, state=state)) is True


def test_evaluator_rejects_syntax_it_does_not_model() -> None:
    with pytest.raises(ValueError):
        _translate("format('{0}', github.sha) == 'x'")
