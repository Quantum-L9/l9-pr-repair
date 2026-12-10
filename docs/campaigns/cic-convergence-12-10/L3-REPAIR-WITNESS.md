# L3-REPAIR — CNV-11 bounded round-trip witness

Campaign `cic-convergence-12-10`, lane L3-REPAIR. Operator disposition CNV-11:
"BOUNDED ACTIVATION ONLY". CTO record: CIC11.

This file is the authorized mutation scope of the witness. A review finding on
this file is the input the existing PR Repair mechanism repairs at tier T1.

## Bounds

- Target: this PR only. The push-capable workflow exists only on branch
  `agent/l3-repair/cnv11-witness`. `pull_request_review` runs use the workflow
  from the PR's merge ref. The job also checks `head.ref` against this branch and the PR number against
  #115.
- Ceiling: T1. `.github/workflows/`, `tests/` and `tools/` classify as T2, so
  the approval gate holds any finding on them.
- Mutation scope: this file.
- No merge, no protected-branch mutation, no other PR enabled.

## Witness record

| Step | Evidence |
|---|---|
| Review comment id | pending |
| PR Repair run id | pending |
| Repair commit sha | pending |
| Thread resolved | pending |
| Workflow restored to main | pending |
| PR closed unmerged | pending |
| `PR_REPAIR_ENABLED` reset | pending (operator) |

## Known limitation

The executor has no per-file allowlist (`AppConfig`). The scope rests on three
things:

- the T1 write ceiling;
- the branch-only, head-ref-guarded workflow;
- Copilot anchoring suggestions to lines this PR changes.

The executor does not enforce the scope itself.
