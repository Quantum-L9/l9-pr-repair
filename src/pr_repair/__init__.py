# --- L9_META ---
# l9_schema: 1
# origin: pr_repair_pipeline
# engine: pr_repair
# layer: [runtime]
# tags: [pr_repair, package, export]
# owner: platform
# status: active
# --- /L9_META ---

from __future__ import annotations

import importlib
from typing import Any

__all__ = ["AppConfig", "load_config", "run_pipeline"]

# Lazy exports (PEP 562). Importing any submodule runs this file first, so an
# eager `run_pipeline` import here loaded the whole executor, including its
# push and rollback path, into the bounded proposer (`pr_repair.delegation`,
# ADR-002). The names stay available; they load on first use.
_EXPORTS = {
    "AppConfig": "pr_repair.config",
    "load_config": "pr_repair.config",
    "run_pipeline": "pr_repair.pipeline.run_pipeline",
}


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    value = getattr(importlib.import_module(_EXPORTS[name]), name)
    globals()[name] = value
    return value
