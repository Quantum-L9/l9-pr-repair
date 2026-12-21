"""The bounded proposer loads no mutation machinery at runtime (ADR-002).

`test_proposer_imports_no_mutation_machinery` checks source text. That missed
the real coupling: importing any `pr_repair` submodule runs the package
`__init__`, which imported the pipeline, and the CLI imported the executor at
module top, so `pr-repair propose` ran with the push and rollback path loaded.
These tests look at `sys.modules` in a fresh interpreter instead.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

# Executor, verification, push, rollback and review-ingest code (ADR-002 stage 3).
MUTATION_MACHINERY = (
    "pr_repair.pipeline",
    "pr_repair.repair",
    "pr_repair.patching",
    "pr_repair.workspace",
    "pr_repair.rollback",
    "pr_repair.verification",
    "pr_repair.connectors",
    "pr_repair.output",
    "pr_repair.orchestration",
    "pr_repair.planning",
    "pr_repair.llm",
    "pr_repair.review_ingest",
)

_PROBE = """
import json, sys
for name in sys.argv[1:]:
    __import__(name)
if "pr_repair.cli" in sys.argv[1:]:
    sys.modules["pr_repair.cli"].build_parser().parse_args(
        ["propose", "--request", "r.json", "--rationale", "x", "--output", "o.json"]
    )
print(json.dumps(sorted(m for m in sys.modules if m.startswith("pr_repair"))))
"""


def _loaded_after_import(*modules: str) -> list[str]:
    environment = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    completed = subprocess.run(
        [sys.executable, "-c", _PROBE, *modules],
        capture_output=True,
        text=True,
        check=True,
        env=environment,
    )
    loaded: list[str] = json.loads(completed.stdout)
    return loaded


@pytest.mark.parametrize(
    "modules",
    [
        ("pr_repair.delegation",),
        ("pr_repair.delegation.command",),
        ("pr_repair.cli",),
    ],
    ids=["delegation", "propose-command", "cli-propose"],
)
def test_proposer_path_loads_no_mutation_machinery(modules: tuple[str, ...]) -> None:
    loaded = _loaded_after_import(*modules)
    leaked = [name for name in loaded if name.startswith(MUTATION_MACHINERY)]
    assert not leaked, leaked


def test_executor_names_still_resolve_on_demand() -> None:
    """Laziness is not removal: the executor's entry points still load when used."""
    import pr_repair
    from pr_repair import cli

    assert callable(pr_repair.run_pipeline)
    assert callable(cli.run_pipeline)
    assert callable(cli.run_verification)
