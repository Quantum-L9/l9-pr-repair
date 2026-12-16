# ADR-002: PR_Repair becomes the resolver's bounded proposer

| Field | Value |
|-------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-16 |
| **Deciders** | Repository owner (CI-constellation integration plan of 2026-12-16, decision 2) |
| **Scope** | l9-pr-repair, l9-ci-debt-resolver |
| **Counterpart** | l9-ci-debt-resolver ADR-RESOLVER-030 |

## Context

`GOVERNANCE.md` recorded that two systems were each built as the organisation's
repair owner, and required one of two outcomes: implement the resolver's
`l9.pr-repair-request/v1` / `l9.pr-repair-proposal/v1` protocol here and drop
this repository's executor, verification and push path, or have the resolver
retire its delegation phase.

## Decision

The first outcome is taken. This repository becomes the resolver's bounded
proposer: given a request, it answers with a proposal and concludes nothing.
The transition is staged:

1. **Protocol, push off (this ADR's first change).** A proposer validates a
   request against the resolver's request schema and answers with a signed
   `l9.pr-repair-proposal/v1`. It never writes, pushes, merges, reruns or
   verifies anything remote. The shipped workflow keeps `contents: read` and
   `PR_FIX_ALLOW_PUSH: '0'`.
2. **One proven round trip.** A resolver-built request is answered with a
   proposal the resolver verifies and re-enters through its P3 path.
3. **Executor removal.** Only after step 2 is this repository's executor,
   verification and push path removed, and the resolver's delegation status
   moved to `supported`.

## Consequences

- Until step 3 both loops exist in the tree. The proposer path is the only one
  that speaks the resolver protocol, and it has no mutation authority.
- The resolver contracts are vendored byte-identically with SHA-256 pins; the
  resolver stays their owner.
- `resolver_delegation_implemented` becomes `proposer_only`, not `true`: the
  resolver still reports delegation `unsupported` until step 3.
