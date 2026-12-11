"""pyproject.toml declares every dependency under its PEP 503 normalized name.

Dependabot's uv updater rewrites a requirement in pyproject.toml with a
case-sensitive regular expression built from the dependency's normalized name
(dependabot-core ``uv/lib/dependabot/uv/file_updater/lock_file_updater.rb``,
``replace_dep`` / ``escape_package_name``: it folds ``-``, ``_`` and ``.``
together but not letter case). A declaration spelled ``"PyYAML>=6.0"`` is never
matched by ``pyyaml``, so the update fails with
``dependency_file_content_not_changed`` and the package is never bumped. The
same class broke the uv updates of Quantum-L9/l9-ci-sdk (#177) and
Quantum-L9/l9-ci-debt-lsp (#110); this test is carried over from l9-ci-sdk.

Declaring the normalized name keeps every runtime dependency and every
``[dependency-groups]`` entry reachable by the repository's managed Dependabot
configuration. Installers compare names after normalization, so the spelling
changes no resolution.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = ROOT / "pyproject.toml"

# PEP 508 distribution name at the start of a requirement string.
_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _normalize(name: str) -> str:
    """PEP 503 normalized form."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _declared_requirements() -> list[str]:
    pyproject = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    project = pyproject["project"]
    requirements = list(project.get("dependencies", []))
    for group in project.get("optional-dependencies", {}).values():
        requirements.extend(group)
    # PEP 735 groups: strings are requirements; {include-group = ...} tables are not.
    for group in pyproject.get("dependency-groups", {}).values():
        requirements.extend(entry for entry in group if isinstance(entry, str))
    requirements.extend(pyproject.get("build-system", {}).get("requires", []))
    return requirements


def test_pyproject_declares_requirements() -> None:
    # Guard against a vacuous pass: the check below must see real entries.
    names = {_normalize(m.group(1)) for r in _declared_requirements() if (m := _NAME.match(r))}
    assert {"pydantic", "pyyaml", "types-pyyaml", "mypy"} <= names


def test_dependency_names_are_pep503_normalized() -> None:
    offenders = []
    for requirement in _declared_requirements():
        match = _NAME.match(requirement)
        assert match, f"unparseable requirement in pyproject.toml: {requirement!r}"
        name = match.group(1)
        if name != _normalize(name):
            offenders.append(f"{requirement!r} -> {_normalize(name)!r}")
    assert not offenders, (
        "pyproject.toml must spell each dependency by its PEP 503 normalized "
        "name, or Dependabot's case-sensitive uv updater cannot bump it: " + "; ".join(offenders)
    )
