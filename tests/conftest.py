"""Shared test isolation."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolated_repair_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Give every test its own retry-claim store, outside any test workspace.

    The retry guard persists claims durably (default ~/.local/state/l9-repairs).
    Without this, one test's claim blocks another test's identical edit, and a
    test run writes into the developer's home directory.
    """
    monkeypatch.setenv("L9_REPAIR_STATE_DIR", str(tmp_path_factory.mktemp("repair-state")))
    monkeypatch.delenv("L9_RESOLVER_REPOSITORY", raising=False)
