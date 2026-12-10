"""The PR Repair workflow's env defaults must load through ``load_config``.

Regression: the workflow defaulted ``PR_FIX_WRITE_CEILING`` to ``'t1'`` while
``TierLevel`` values are upper-case (``'T1'``), so every armed run crashed in
``load_config`` with ``ValueError: 't1' is not a valid TierLevel`` before the
pipeline read its payload.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from pr_repair.config import load_config
from pr_repair.types import TierLevel

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "pr-repair.yml"

# `${{ vars.NAME || 'default' }}` -> 'default'
_DEFAULT = re.compile(r"\$\{\{\s*vars\.\w+\s*\|\|\s*'([^']*)'\s*\}\}")


def _run_step_env() -> dict[str, str]:
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["actuate"]["steps"]
    run_step = next(step for step in steps if step.get("run", "").find("pr_repair run") != -1)
    return {str(key): str(value) for key, value in run_step["env"].items()}


def _unset_variable_default(expression: str) -> str | None:
    match = _DEFAULT.fullmatch(expression.strip())
    return match.group(1) if match else None


def test_write_ceiling_default_is_a_valid_tier() -> None:
    default = _unset_variable_default(_run_step_env()["PR_FIX_WRITE_CEILING"])
    assert default is not None, "PR_FIX_WRITE_CEILING must fall back to a literal default"
    assert TierLevel(default) is TierLevel.t1


def test_workflow_defaults_load_through_config(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, expression in _run_step_env().items():
        default = _unset_variable_default(expression)
        if default is not None:
            monkeypatch.setenv(name, default)
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Quantum-L9/l9-pr-repair")
    config = load_config()
    assert config.write_ceiling is TierLevel.t1
