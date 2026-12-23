# Changelog

## Unreleased

- The bounded proposer answers `l9.pr-repair-request/v2`. An operation is signed
  only when it cites evidence the request states; a version 1 request is refused.
- ADR-002 Amendment 1: this repository keeps its own repair loop (owner decision
  FO-22), and resolver delegation no longer waits for its removal.

## 0.4.0 - 2026-12-11

First release through Core's release engine (`.l9/release.json`, adapter
`python-uv`, version authority `pyproject.toml`).

- Review admission: authenticated, enabled review-tool reviews start the PR
  Repair job, Copilot's webhook identity included (#109, #110).
- GitGuardian adapter retired; Core's gitleaks check owns secret scanning
  (#102, #111).
- A repair commits only inside its plan's declared mutation scope and fails
  closed otherwise (#116).
- Multi-line review suggestions keep their full range, and a pushed repair
  answers and resolves its review thread (#117).
- Dependencies are declared by their PEP 503 normalized names (#118).
- Repository execution moved to make-v2 under Core (#104).

## v3

- Removed generated caches and bytecode artifacts.
- Preserved validated V2 behavior and tests.
- Added explicit rollback package boundary as a compatibility surface over validated workspace rollback implementation.
- Regenerated canonical docs for a single repo identity.
- Regenerated manifest from actual filesystem state.
- Regenerated validation report from executed checks.

## v2

- Restored clustering and candidate generation from the original pack.
- Preserved ingestion and normalization layers.
- Removed bundle recursion from the clean pack.

## v1

- Consolidated PR repair bundles into a canonical repository pack.
