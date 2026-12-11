# L3-REPAIR — PR Repair convergence + one authentic round trip

Campaign: `cic-convergence-12-10`. Lane repository: `Quantum-L9/l9-pr-repair`, base `main`.

Brief-SHA256: c340caa6d96708a22b1d2f4eadae528a428dd4eb62245625fac633e7c8cb4d5b

The hash covers the brief's OBJECTIVE, WRITE PATHS, SPEC and NON-GOALS sections as
the CTO issued them (UTF-8, LF line endings).

## Objective

1. Bring each of the 8 open PRs (#106, #102, #101, #96, #92, #90, #88, #87) to
   merge-ready, or close it with its successor named.
2. Prove one authentic review-to-repair round trip with the existing PR Repair
   mechanism. No new executor, envelope or workflow engine.

## Acceptance

- Every one of the 8 PRs ends ready-to-merge (green at its live head), or closed with
  its successor named.
- One round trip evidenced: review comment id → PR Repair run id (success) → repair
  commit sha on the reviewed PR → thread resolved.
- No new executor, envelope or workflow engine is added. This PR adds only this file.

## Non-goals

New repair features, new review bots, consumer-specific repair hacks.

## PR convergence record (2026-12-10)

| PR | Outcome | Change and the blocker it removes |
|---|---|---|
| #106 | Green at `3670251`, mergeable `clean` | None needed. |
| #101 | Green at `a17a93d`, mergeable `clean` | None needed. Its ruff, mypy and pytest bumps do not reach CI: #106 makes the CI venv install Core's locked versions of those three tools. |
| #102 | Main merged (`2c77bca`). Green, `clean`. | The red "Analyze (central Core)" run came from a stale base. Merging main cleared it. |
| #111 | New. Stacked on #102. | #109 merged after #102 forked and admitted `gitguardian[bot]` reviews in the job guard and in `_REVIEW_APP_LOGINS`. With the adapter retired, that admission would start a job for a tool that has no adapter. #111 removes the admission and asserts the retired tool is neither admitted nor attributed. It is a separate PR because the publication gate refused adding test files outside #102's existing footprint (ADR-0052). |
| #92 | Main merged. The `pre-commit` ecosystem dropped (`caef0f3`). | #104 deleted `.pre-commit-config.yaml`. The renderer's own rule emits the pre-commit block only when that file exists. |
| #96 | Main merged (`7a5d696`). | `sha-pins` failed on floating `v4` refs that only the stale base carried. Main pins them now. `@dependabot rebase` was not available from this surface, because bot commands are neutralized. |
| #88 | Main merged (`7c3afc3`). `uv lock --check` passes. | The red GitGuardian check came from the ggshield workflow, which #95 removed. The stale base still ran it. |
| #87 | Closed. Superseded by #104. | `main` already locks urllib3 2.8.0 (#104, `ccbff10`). |
| #90 | Closed. Superseded by #104. | `main` already locks certifi 2026.10.19 (#104, `ccbff10`). |

## Round trip: finding

The existing mechanism cannot land a repair commit on a PR as it is wired:

- `.github/workflows/pr-repair.yml` hard-codes `PR_FIX_ALLOW_PUSH: '0'`, with the
  comment "pushing requires a deliberate workflow edit". Its permissions are
  `contents: read` and `pull-requests: read`.
- `PR_FIX_MODE` defaults to `dry_run`. The job runs only when the repository variable
  `PR_REPAIR_ENABLED == 'true'`. The session proxy cannot read Actions variables, so
  that value is unknown.
- Every `pull_request_review` run of this workflow since 2026-08-30 is `skipped` or
  `failure`. Examples: 48414559622, 48414253325, 46492716774. Bot-triggered runs were
  held for operator approval (lane D record, run 48414253325).

The executor already supports pushing. `ExecutionMode.repair_verify_and_push` with
`allow_push` reaches `GitHubPRBranchConnector` (`src/pr_repair/connectors/github_pr_branch.py:35-44`).
The approval gate passes a T1 or T2 plan that sits within the write ceiling
(`src/pr_repair/planning/approval_gate.py:18-40`). So the gap is configuration, not
construction. Three changes would close it:

1. Workflow: `contents: write` and `pull-requests: write`, and `PR_FIX_ALLOW_PUSH` read
   from a repository variable instead of the hard-coded `'0'`.
2. Repository variables: `PR_REPAIR_ENABLED=true` and
   `PR_REPAIR_MODE=repair_verify_and_push`. Keep the write ceiling at T1.
3. Approval to run the bot-triggered workflow.

So step 3 of the acceptance chain (repair commit sha on the reviewed PR) needs one of
two things: (a) the push gate enabled in the workflow, which changes the safety model,
or (b) the repository variables plus a non-dry-run mode, which are operator-reserved.
Both are escalated to the CTO. Neither is implemented in this lane.

## Decision record (AUTONOMY-001..003)

Decisions resolved without escalation, and the evidence that settled each:

- #87 and #90 are closed rather than rebased. Evidence: `main` already holds the
  versions they bump (#104). Closing them retires superseded work, with the successor
  named in each closing comment (AUTONOMY-003).
- #101 is kept rather than closed. Evidence: #106 makes the tool versions in `uv.lock`
  irrelevant to CI. #101's other bumps (pydantic, python-dotenv, pyyaml) are valid
  minor and patch updates.
- Dependabot branches #96 and #88 are converged by merging main into them. Evidence:
  bot commands are neutralized on this surface. Merging the base into the head is the
  sanctioned conflict path, and it rewrites no history.
- #92's `pre-commit` block is dropped. Evidence: the file header states the renderer's
  rule, and `.pre-commit-config.yaml` is absent on `main`.
- The GitGuardian admission cleanup goes in a stacked child PR (#111), not in #102.
  Evidence: the ADR-0052 footprint gate refused new test paths on #102.

Escalated, and why investigation cannot resolve it:

- **Enabling push in `pr-repair.yml`.** The recorded direction (lane D, operator
  decision 2026-12-09) holds the dry-run boundary: no push, comments off, ceiling T1.
  Granting `contents: write` raises the workflow's permission ceiling, which
  AUTONOMY-003 forbids a lane from crossing. This needs authority, not more evidence.
- **Repository Actions variables, and approval of bot-triggered runs.** Both are admin
  settings reserved to the operator. The session proxy cannot even read the variables.

Foundation semantics that removed ambiguity:

- L9-AUTH-001/002: having push code in the executor does not grant authority to push.
- L9-ASSURANCE-001 / L9-UNKNOWN-001: `PR_REPAIR_ENABLED` stays UNKNOWN; this lane does
  not assume it.
- L9-VALIDATION-001: the round-trip acceptance is left unmet and recorded as unmet. It
  is not reinterpreted to fit what dry-run can show.

Genuine semantic gap: the brief requires a repair commit, but the recorded lane D
direction keeps PR Repair at dry-run. These two cannot both hold until someone with
authority over the permission ceiling decides between them.

## Mutation-scope enforcement (founder P0 directive, 2026-12-11)

**Declared.** The planner declares a repair's mutation scope:
`build_repair_plan` sets `RepairPlan.target_files` from the repairable findings, and
the plan is executable only within the write ceiling and outside protected paths
(`src/pr_repair/planning/repair_planner.py`). The LLM lane gates each proposal per
finding (`is_apply_eligible`, `src/pr_repair/repair/llm_apply.py`).

**Not enforced (the gap).** At the commit,
`src/pr_repair/workspace/git_ops.py` `commit_changes` ran `git add -A`. It
committed whatever the worktree held after the patch and the verification
command, and both lanes then pushed it.

**Reproduced.** On `main` `e8809c0`: a T1 plan scoped to `docs/note.md`, whose
verification command writes `.github/workflows/injected.yml` (a T2 path), ended
`completed`. It committed both files and pushed.

**Fix (one owner, fail closed).** `commit_changes` now takes a required
`allowed_paths`. It raises `RepairScopeViolation` before staging when the scope is
empty or any changed path lies outside it; untracked files and both sides of a
rename count. It stages only the scoped paths and rechecks the commit. Callers pass
their declared scope:

- the deterministic executor passes `plan.target_files`;
- the LLM lane passes the gated findings' paths, never what an LLM instruction or a
  retry wrote.

On a violation each lane's existing rollback runs and nothing is pushed. Tests:
`tests/unit/test_repair_mutation_scope.py`.
