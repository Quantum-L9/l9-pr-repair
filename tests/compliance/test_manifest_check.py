"""``make validate`` says when MANIFEST.md is stale, before the nightly does."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_manifest", ROOT / "scripts/check_manifest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.py").write_text("x\n", encoding="utf-8")
    (tmp_path / "docs é.md").write_text("x\n", encoding="utf-8")
    (tmp_path / "MANIFEST.md").write_text(
        "# Consolidated Manifest\n\nFiles: 2\n\n## Contents\n\n- `docs é.md`\n- `src/a.py`\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    return tmp_path


def test_a_manifest_that_lists_every_tracked_file_passes(repo: Path) -> None:
    assert _load().problems(repo) == []


def test_an_added_file_is_named(repo: Path) -> None:
    (repo / "src/b.py").write_text("x\n", encoding="utf-8")
    assert _load().problems(repo) == [], "an untracked file is not in the manifest's scope"
    subprocess.run(["git", "-C", str(repo), "add", "src/b.py"], check=True)
    assert _load().problems(repo) == ["not listed: src/b.py"]


def test_a_removed_file_is_named(repo: Path) -> None:
    subprocess.run(["git", "-C", str(repo), "rm", "-q", "--cached", "src/a.py"], check=True)
    assert _load().problems(repo) == ["listed but not tracked: src/a.py"]


def test_validate_runs_the_check() -> None:
    recipe = (ROOT / "Repo.mk").read_text(encoding="utf-8")
    validate = recipe.split("\nrepo-validate:", 1)[1].split("\n\n", 1)[0]
    assert "scripts/check_manifest.py" in validate


def test_the_sdk_is_declared_as_the_generator() -> None:
    declaration = json.loads((ROOT / ".l9/repository-manifest.json").read_text(encoding="utf-8"))
    assert declaration == {
        "schema": "l9.repository-manifest-generator/v1",
        "manifest": "MANIFEST.md",
        "generator": {"kind": "l9-ci-sdk", "tracked_only": True},
    }
