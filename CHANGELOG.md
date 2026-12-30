# Changelog

## Unreleased

- The router shim pins LLM-Router at its commit of 2026-12-30. The previous pin sent
  repairs to models that OpenRouter no longer offers, and needed a GitHub Packages login
  to install. The shim now needs Node.js 22.12 or later, as the router does. The LLM lane
  stays off by default.

## 0.5.0 - 2026-12-23

The first tag that contains the bounded proposer. Nothing is enabled by
installing it.

- `pr-repair propose` answers a repair request from `l9-ci-debt-resolver` with a
  signed proposal and changes nothing itself (ADR-002, #124, #129).
- It answers `l9.pr-repair-request/v2`. An operation is signed only when it cites
  evidence the request states; a version 1 request is refused (#133).
- ADR-002 Amendment 1: this repository keeps its own repair loop (owner decision
  FO-22), and resolver delegation no longer waits for its removal (#133).
- A repair that repeats an earlier effective edit is refused (#125).
- A proposal can cite an independently reviewed diagnosis (ADR-003, #125). Review
  arguments are refused unless explicitly enabled (FO-21, #130).
- The copied Core workflow caller is gone; Core runs its own checks (#124).
- `make validate` names the paths when `MANIFEST.md` is stale (#132).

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
