# ADR-003: PR_Repair cites a reviewed shared diagnosis; it never owns the review

| Field | Value |
|-------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-19 |
| **Deciders** | Repository owner (decision of 2026-12-19, CI constellation shared-diagnosis pilot, GAR finding F3) |
| **Scope** | l9-pr-repair, l9-ci-debt-intelligence, l9-ci-debt-resolver |
| **Counterpart** | l9-ci-debt-intelligence ADR-INTEL-034; l9-ci-debt-resolver ADR-RESOLVER-031 |

> **Note 2026-12-21 (founder decision FO-21): this path is unwired.** Learning comes only from CI
> failures and the fixes that resolved them, never from reviews or comments. `pr-repair propose`
> refuses `--review`, `--diagnosis` and `--trusted-review-sha256` unless
> `PR_REPAIR_REVIEW_CITATION_ENABLED=1` is set; it is off by default. Nothing is deleted (FO-22).

## Context

The shared-diagnosis pilot lets one cause, investigated once and confirmed by a human reviewer, be cited by distinct local repair cases in different repositories. PR_Repair is the bounded proposer for the resolver (ADR-002). It needs to read the reviewer's confirmation and cite it in a local proposal. Before this record, the review, candidate and observation formats were checked inline with no owner.

## Decision

1. **Ownership.**
   - l9-ci-debt-intelligence owns `l9.incident-review/v1` and the embedded `l9.incident-candidate/v1` (ADR-INTEL-034).
   - l9-ci-debt-resolver owns `l9.incident-observation/v1`, whose rows, minus `mac`, are the candidate's members (ADR-RESOLVER-031).
   - PR_Repair owns none of them.
2. **Byte-identical copy.** PR_Repair keeps `src/pr_repair/delegation/schemas/incident-review.schema.json` as a byte-identical copy. `PROVENANCE.json` records its owner, source path, source revision and sha256, and `tests/delegation/test_bounded_proposer.py` pins the sha256. A change upstream is a re-copy, never an edit here.
3. **Validation.** `pr_repair.delegation.incident.diagnosis_reference` validates the review against that schema before anything else. A review off its contract is refused even when it is correctly pinned.
4. **Trust.** A review is trusted only when the SHA-256 of its canonical JSON equals the pin read from the independent, revocable active-review register at the time of use. A pin from the payload or a cached environment is never trusted. Without a current pin, local investigation continues with no shared evidence.
5. **What a review can change.** A review never supplies operations, and PR_Repair never copies an operation from one. `propose_with_diagnosis` appends a reference (diagnosis sha256 and local evidence commitment) to a locally written rationale, then signs through the existing proposer. Every ADR-002 bound and every resolver callback check stays in force.

## Consequences

- The module is dormant: nothing in this repository calls it.
- Activation needs three things, none provisioned:
  - the active-review register;
  - its reviewer authority;
  - an authorized trusted caller.
- `tests/delegation/test_incident_reference.py` holds the consumer side: a pinned, valid review is cited; off-contract, unpinned or expired reviews are refused; changed diagnosis bytes are refused; uncovered requests are refused.
- After l9-ci-debt-intelligence merges its contract, re-copy the schema with the `main` revision as `source_revision`.

## Amendment 2026-12-19: opt-in CLI caller; provenance reconciled

- **A caller exists.** `pr-repair propose` (`src/pr_repair/delegation/command.py`) is an opt-in command. With `--review`, `--diagnosis` and `--trusted-review-sha256` it calls `propose_with_diagnosis`; without them it calls the plain proposer. Supplying only some of the three is refused. Nothing else in this repository calls the module, and no existing command changed. The "dormant" consequence above now reads: dormant unless an operator invokes this command.
- **The pin is caller-supplied.** No active-review register exists, so decision 4 cannot be met by a lookup. The command takes the pin as an explicit argument and the caller answers for its origin. It must come from the operator's independent record, never from the review file. This is weaker than decision 4 and does not replace it.
- **Still operator-owned, still unprovisioned.** The active-review register and its reviewer authority. When the register exists, the pin is read from it at the time of use and the argument is retired.
- **Callback key.** Read only from the `PR_REPAIR_CALLBACK_KEY` environment variable; a missing key or one under 32 bytes is refused. Every refusal exits non-zero and writes no output file.
- **Provenance reconciliation: done.** `PROVENANCE.json` records `source_revision` `c0d279814846d344abe5a9daef1e5938b8d8237d` (the l9-ci-debt-intelligence `main` merge) for `incident-review.schema.json`. The schema at that revision is byte-identical to the copy here (sha256 `d618feae1599b06c00ee08e722fa6099029786ddfb0de5eb0c83b863ec00df02`), so no re-copy was needed.
