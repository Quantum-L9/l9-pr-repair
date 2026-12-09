# Lane D — PR Repair first operational use (CI Activation Sprint II)

## Spec (from the CTO lane brief)

Exercise the existing review-triggered PR Repair workflow
(`.github/workflows/pr-repair.yml`) in `Quantum-L9/l9-pr-repair`, on a genuine
eligible review of a genuine PR in this repository. Dry-run only: no pushed
repairs, no automatic merge, no comment publication, no fleet rollout.

Acceptance:

- A real dry-run of the review-triggered workflow on a genuine eligible review
  (run URL, inputs, revision).
- The actual repair artifacts inspected, with a usefulness verdict per artifact
  backed by evidence (applies cleanly? addresses the review? minimal?).
- Blocking defects fixed with tests, or named as CTO-BLOCKER with owner.
- Required checks green before merge of any PR.

Constraints: zero new features, zero architectural expansion; fix only defects
that directly block activation; never fabricate a review.

## Step 1 — workflow, trigger, eligibility, dry-run switch

Line numbers in this section are at `48f74f5`. After #107 (`b7a4a17`) the
workflow guards sit one line lower (`pr-repair.yml:75-77`).

| Concern | Where | Value |
|---|---|---|
| Trigger | `.github/workflows/pr-repair.yml:53-55` | `pull_request_review: [submitted]` |
| Master switch | `pr-repair.yml:74` | repo variable `PR_REPAIR_ENABLED == 'true'` |
| Fork guard | `pr-repair.yml:75` | head repo == this repo |
| State guard | `pr-repair.yml:76` | `review.state != 'commented'` |
| Tool detection | `src/pr_repair/server/github_webhook.py:52-83` | reviewer login contains `copilot`/`coderabbit`/`sonar`/`gitguardian`/`ggshield`, else exit 3 (skip) |
| Tool enable | `pr-repair.yml:106-109`, `src/pr_repair/review_ingest.py:74-84` | only Copilot on by default |
| Dry-run switch | `pr-repair.yml:137` | `PR_FIX_MODE = vars.PR_REPAIR_MODE \|\| 'dry_run'` |
| Push | `pr-repair.yml:142` | `PR_FIX_ALLOW_PUSH: '0'` (hard-coded) |
| Comments | `pr-repair.yml:138`, permissions `:59-61` | `PR_REPAIR_POST_COMMENT` default `0`; `pull-requests: read` |
| LLM lane | `src/pr_repair/config.py:117`, `src/pr_repair/llm/client.py:49-52` | `PR_FIX_LLM_ENABLED` unset in the workflow, so the default client abstains on every finding |

## Evidence (2026-12-09)

### No genuine eligible review exists, and none can be produced as wired

Every review submitted on every PR in this repository (REST
`GET /repos/Quantum-L9/l9-pr-repair/pulls/{n}/reviews`, all PRs):

| Reviewer | State | PR count |
|---|---|---|
| `copilot-pull-request-reviewer[bot]` | COMMENTED | 12 |
| `cryptoxdog` | COMMENTED | 7 |
| `chatgpt-codex-connector[bot]` | COMMENTED | 4 |
| `github-code-quality[bot]` | COMMENTED | 1 |
| `cryptoxdog` | APPROVED | 1 |

The only enabled tool (Copilot) has only ever submitted `COMMENTED` reviews
(17 Copilot reviews, PRs #2–#63), and the state guard at `pr-repair.yml:76`
skips `commented`. The one non-`COMMENTED` review is a human's, which
`detect_tool` cannot attribute to a tool (exit 3). The intersection
"tool-attributed AND not `commented` AND tool enabled" is empty, both
historically and structurally for Copilot.

Workflow run history (`GET .../actions/workflows/pr-repair.yml/runs`): every
`pull_request_review` run is `skipped` at the job `if`, for example
[46492716774](https://github.com/Quantum-L9/l9-pr-repair/actions/runs/46492716774)
(PR #102, 2026-11-30). Run
[33683642206](https://github.com/Quantum-L9/l9-pr-repair/actions/runs/33683642206)
is `failure` with zero jobs (workflow startup failure at `3567fd0`), not an
actuation. The workflow has never actuated.

`PR_REPAIR_ENABLED` value: UNKNOWN. The session proxy refuses
`GET /repos/{o}/{r}/actions/variables` (HTTP 403). The skips above are fully
explained by the state guard whatever its value.

No Copilot (or any) review comment in this repository's history carries a
` ```suggestion ` block, so the deterministic autofix lane has never had input.

### Defect fixed: the workflow's write-ceiling default crashed every armed run

`pr-repair.yml:139` defaulted `PR_FIX_WRITE_CEILING` to `'t1'`; `TierLevel`
values are `T0`..`T5` (`src/pr_repair/types.py:47-53`), and `.env.example`,
`AGENT.md` and `config.py:110` all use `T1`. With `PR_REPAIR_WRITE_CEILING`
unset, `pr-repair run` raised `ValueError: 't1' is not a valid TierLevel` in
`load_config` before reading the payload. Fixed in the workflow, which was the
outlier. Regression test: `tests/compliance/test_pr_repair_workflow_defaults.py`
(2 failed against `origin/main`'s workflow, 2 passed with the fix).

### Offline dry-run on a genuine past Copilot review (not the workflow run)

This is evidence about the pipeline's output, not the acceptance run. Input:
the 5 Copilot review comments on PR #20 (head `a3473ef4`), fetched over REST
and shaped into the `--context` form `ingest-review` defines. Commands:
`python -m pr_repair ingest-review --context …` then `python -m pr_repair run`
with `PR_FIX_MODE=dry_run PR_FIX_ALLOW_PUSH=0 PR_FIX_POST_COMMENT=0
PR_FIX_WRITE_CEILING=T1`. Revision: `48f74f5` plus this lane's fix.

| Artifact | sha256 (prefix) | Verdict |
|---|---|---|
| `agent_review_payload.json` | `8738879e7ecf` | Correct: 5 findings, 0 autofix (no suggestion blocks), schema-valid. |
| `repair_plan.json` | `1cfa89c96489` | Not useful as a repair: `repairable_findings=0`, `target_files=[]`. |
| `llm_proposals.json` | `fc3dc4ab7d72` | Not useful: all 5 `abstained` (model `""`; LLM lane disabled). |
| `repair_execution.json` | n/a | `approval_required`, `modified_files=[]`, nothing to apply. |
| `pr_commentary.md` | `82ca9fe0d7a3` | Partly useful triage table. One misclassification: the `payload` type-guard comment is tagged `typing_failure` because `_infer_category` (`src/pr_repair/tools/copilot.py`) matches the substring `type`. |

Verdict: as wired today, the workflow can produce triage and commentary
artifacts but no repair (no patch, so "applies cleanly" and "minimal" cannot
be assessed). A repair needs either a ` ```suggestion ` block from a reviewer
or the LLM lane enabled. Enabling the LLM lane is outside this lane's scope.

## Outcome: end-to-end actuation is structurally unreachable as wired

CTO decision (lane D, 2026-12-09): close the lane on this finding. No live
dry-run was triggered, because no review can reach `pr-repair run`. No
eligibility rule was changed (Sprint II: zero new features, no gate changes).

Two independent gates, each sufficient on its own to stop every review that
the other admits (references at `b7a4a17`):

1. **Tool reviews stop at the job guard.** `pr-repair.yml:77` skips
   `review.state == 'commented'`. Copilot, the only tool enabled by default,
   has submitted only `COMMENTED` reviews in this repository (17 of 17), so the
   job never starts for it.
2. **Human reviews stop at ingest.** A human `approved` or `changes_requested`
   review passes the job guard, but `collect_payload`
   (`src/pr_repair/review_ingest.py:280-307`) attributes a review only to a
   reviewer login containing `copilot`, `coderabbit` or `sonar`; anything else
   raises `ReviewSkipped`, ingest exits 3 (`review_ingest.py:468`), and the
   `pr-repair run` and upload steps (`pr-repair.yml:133`, `:152`) do not run.
   The Copilot adapter additionally keeps only Copilot-authored threads
   (`src/pr_repair/tools/copilot.py:32`, `:50`).

Reproduction of gate 2 on `b7a4a17`: `collect_payload` called with a
`pull_request_review` event whose review is `changes_requested` by
`cryptoxdog`, enabled tools `{copilot}`, returned
`SKIPPED: no recognized review tool attributed to this event`.

What the pipeline does once it receives input is recorded above (offline
dry-run on PR #20): triage and commentary only, no patch, because no review
comment in this repository's history carries a ` ```suggestion ` block and the
workflow leaves the LLM lane disabled.

### Decision item for a later sprint (owner: CI CTO)

Make one review path reach `pr-repair run`. The two minimal options, neither
implemented here:

- **A. Admit tool-authored `commented` reviews at the job guard.** Keep
  skipping `commented` reviews, except where the reviewer login matches an
  enabled tool (today: contains `copilot`). Human comment-only reviews stay
  excluded. One-expression change at `pr-repair.yml:77`.
- **B. Attribute human reviews at ingest.** Let `collect_payload` accept a
  non-tool `approved` or `changes_requested` review through an explicit
  human adapter, so a reviewer's ` ```suggestion ` blocks become autofix
  candidates. Needs a new adapter and its thread filter: a feature, not a
  one-line change.

Either option still yields a patch only when a review carries a
` ```suggestion ` block (or the LLM lane is enabled, a separate decision).
Before activating either, confirm the repository variable
`PR_REPAIR_ENABLED` is `true` (operator: `gh variable list -R
Quantum-L9/l9-pr-repair`); the session proxy cannot read Actions variables.

## Re-opened: Option A implemented (operator decision, 2026-12-09)

The operator did not accept deferring the trigger incompatibility. The CTO
re-opened lane D for Option A only, narrowed to authenticated reviews from
enabled tools. Option B (human reviews) is not implemented: humans stay
skipped exactly as before. Dry-run boundary unchanged: no push
(`PR_FIX_ALLOW_PUSH: '0'`), comments off, write ceiling T1, no new adapter, no
LLM change.

Predicates changed:

| Gate | Where | Before | After |
|---|---|---|---|
| State gate | `.github/workflows/pr-repair.yml`, job `if:` | `review.state != 'commented'` | `review.state != 'commented'` **or** (`review.user.type == 'Bot'` **and** login is exactly an enabled tool's app: `copilot-pull-request-reviewer[bot]` (`PR_REPAIR_TOOL_COPILOT`, default `'1'`), `coderabbitai[bot]` (`PR_REPAIR_TOOL_CODERABBIT == '1'`), `sonarcloud[bot]`/`sonarqubecloud[bot]` (`PR_REPAIR_TOOL_SONARCLOUD == '1'`), `gitguardian[bot]` (`PR_REPAIR_TOOL_GITGUARDIAN == '1'`)) |
| Ingest attribution | `src/pr_repair/server/github_webhook.py`, `detect_tool` (review branch), `_REVIEW_APP_LOGINS`, `_is_github_app_account` | any review login containing a tool name | only an app account (`[bot]` login, `type == 'Bot'` when present) whose login is exactly that tool's app login |

The ingest change narrows, never widens: a person whose login contains a tool
name (e.g. `copilot-fan`) was attributed to that tool before and is refused
now, and so is another app whose name contains a tool name (e.g.
`unrelated-copilot-helper[bot]`; Copilot review finding on #109). Genuine
Copilot reviews were never refused at ingest; only the state gate stopped
them. GitGuardian's existing opt-in now also covers its `commented` reviews
(second Copilot finding on #109).

Tests:

- `tests/compliance/test_pr_repair_review_admission.py` evaluates the
  workflow's own `if:` expression. The Copilot and enabled-CodeRabbit
  admission tests fail against `4a05eb0` and pass with the fix. Refusals
  checked: human `commented`, lookalike human login, a `[bot]` login not typed
  `Bot`, a non-tool app (Codex), a tool whose variable is off, Copilot
  disabled, master switch off, fork PR. Approve and request-changes reviews
  keep their existing admission.
- `tests/unit/test_review_ingest_admission.py`: the unauthenticated-reviewer
  refusals (3 cases) fail against `4a05eb0` and pass with the fix. Also
  covered: a genuine Copilot `commented` review produces a schema-valid
  payload (this passes on `4a05eb0` too, since ingest never blocked Copilot),
  a non-enabled app and a human review are skipped.

Residual risk, unchanged by this change: the Copilot adapter's thread filter
(`src/pr_repair/tools/copilot.py`) still matches thread comment authors by
login substring, since the GraphQL query returns no account type.

## Follow-up: Copilot's webhook identity (after #109)

The first genuine Copilot review on #109 (review `6269940402`) triggered run
[48414253325](https://github.com/Quantum-L9/l9-pr-repair/actions/runs/48414253325).
GitHub held it for approval; attempt 1 ended `failure` with 0 jobs when #109
merged, and the operator-approved attempt 2 (workflow at `724ac3b`) skipped the
job. Cause: GitHub names the one Copilot account (id 175728472, type `Bot`)
`copilot-pull-request-reviewer[bot]` in the REST reviews API but `Copilot` in
the `pull_request_review` webhook, the issue timeline and review comments. The
job `if:` reads the webhook, so `endsWith(login, '[bot]')` (`724ac3b`
`pr-repair.yml:91`) and, on `01745a7`, the exact-login match
(`pr-repair.yml:93`) were false.

Fix: the job guard and `detect_tool` also accept login `Copilot`, but only with
type `Bot` and account id `175728472`
(`_is_copilot_short_identity` in `src/pr_repair/server/github_webhook.py`).
Another account named `Copilot`, a non-Bot type, or a missing id is refused.
Tests `test_copilot_webhook_identity_starts_the_job` and
`test_copilot_webhook_identity_is_attributed_and_produces_a_payload` fail
against `01745a7` and pass with the fix.
