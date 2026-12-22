"""Fail when ``MANIFEST.md`` no longer lists exactly this repository's tracked files.

The SDK owns the file and its format (``l9-ci manifest generate``). This check
only compares the paths it lists with ``git ls-files``, so a change that adds,
moves or removes a file is told here. Without it the first to notice is the
nightly run: the list went stale and failed ``L9.CI.REPOSITORY_METADATA`` twice
in December 2026 (#121, #131).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "MANIFEST.md"
REGENERATE = "l9-ci manifest generate --repository-root . --output MANIFEST.md --tracked-only"
SHOWN = 10


def listed(text: str) -> set[str]:
    """The paths under ``## Contents``, as the SDK renders them."""
    _, _, contents = text.partition("\n## Contents\n")
    return set(re.findall(r"^- `(.+)`$", contents, flags=re.MULTILINE))


def tracked(root: Path) -> set[str]:
    # -z: git quotes a path with unusual characters otherwise.
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], check=True, capture_output=True, text=True
    ).stdout
    return {path for path in out.split("\0") if path} - {MANIFEST}


def problems(root: Path) -> list[str]:
    in_manifest, in_git = listed((root / MANIFEST).read_text(encoding="utf-8")), tracked(root)
    found = [f"not listed: {path}" for path in sorted(in_git - in_manifest)]
    return found + [f"listed but not tracked: {path}" for path in sorted(in_manifest - in_git)]


def main() -> int:
    found = problems(ROOT)
    if not found:
        return 0
    print(f"{MANIFEST} is stale ({len(found)} path(s)):", file=sys.stderr)
    for line in found[:SHOWN]:
        print(f"  {line}", file=sys.stderr)
    print(f"Regenerate it with the SDK, after `git add`:\n  {REGENERATE}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
