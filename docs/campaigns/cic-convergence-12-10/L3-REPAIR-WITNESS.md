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

## What keeps `main` in dry-run (re-derived from main's `pr-repair.yml`)

`PR_REPAIR_ENABLED` is already `true`. The operator verified this from the
settings page; the session proxy cannot read Actions variables, so it is
UNVERIFIED here. It is the master switch and is not changed for the witness or
the restore. Main's job can still never write, for three independent reasons:

1. `PR_FIX_ALLOW_PUSH: '0'` is hard-coded.
2. `PR_FIX_MODE: ${{ vars.PR_REPAIR_MODE || 'dry_run' }}`, and no `PR_REPAIR_MODE`
   variable exists, so the mode is `dry_run`.
3. `permissions: contents: read, pull-requests: read`.

On `main` the job runs and stops at dry-run. "Restore dry-run" therefore means
`pr-repair.yml` byte-identical to main on this branch, and this PR closed
unmerged. No repository variable changes.

## Trigger

A Copilot review starts the run. Any review with a comment passes the job's
`if:` only when it is not a bare `commented` review or its author is an
enabled tool app. Ingest then attributes only enabled review-tool apps. A
human review, including one posted under the operator's account by Claude, is
refused at ingest: `ReviewSkipped`, exit 3
(`src/pr_repair/review_ingest.py:307`, test
`test_human_review_stays_skipped_at_ingest`). Codex
(`chatgpt-codex-connector[bot]`) is not admitted either.

Observed so far on this PR: runs 48624798971 (Codex review), 48624949473 and
48624954669 (human thread replies) all ended `skipped`. Each was refused at the
job `if:`, as designed.

So the run needs a Copilot review on this PR, requested from the Reviewers
menu. A request through the REST API from this session returned no reviewer.
CodeRabbit or SonarCloud would also work, but only with their variables set to
`1`.

## Known limitation

The executor has no per-file allowlist (`AppConfig`). The scope rests on three
things:

- the T1 write ceiling;
- the branch-only, head-ref-guarded workflow;
- Copilot anchoring suggestions to lines this PR changes.

The executor does not enforce the scope itself.
