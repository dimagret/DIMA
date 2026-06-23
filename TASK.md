# TASK-006

## Title

Approval consistency blocker fix for process engine and shadow preview

## Scope

- resolve stale proposal approval state in the TASK-004 process engine;
- keep `PROCESS_STATE.pending_approval` limited to the current unresolved approval;
- preserve resolved approval records with decision metadata in `APPROVAL_REQUESTS.json`;
- make approved `send_proposal` actions planned, sandbox-only, and not approval-gated again;
- add fail-closed shadow preview validation for cross-file approval inconsistencies;
- keep shadow preview read-only for the process workspace;
- preserve duplicate owner event idempotency.

## Out of scope

- manual edits to existing runtime workspace JSON;
- creating `followup_due` for the current pilot workspace;
- executing `ACTION_PLAN`;
- Telegram, CRM, database, queue, LLM, or production integration;
- live Hermes skill installation;
- git commit, push, merge, PR, deploy.

## Approval Contract

Before owner decision:

- `status = awaiting_approval`;
- `proposal.approval_status = pending`;
- `PROCESS_STATE.pending_approval` contains the matching pending approval;
- `APPROVAL_REQUESTS.json` contains exactly one matching `status=pending` record.

After `owner_approved`:

- `status = followup`;
- `proposal.approval_status = approved`;
- `PROCESS_STATE.pending_approval = null`;
- approval record status is `approved`;
- approval record contains `decision_event_id` and `decided_at`;
- planned `send_proposal` has `requires_approval = false` and the resolved `approval_id`.

After `owner_rejected`:

- `PROCESS_STATE.pending_approval = null`;
- approval record status is `rejected`;
- approval record contains `decision_event_id` and `decided_at`;
- `needs_changes` returns to `collecting_brief`;
- `not_a_fit` moves to `lost`.

Shadow preview:

- `pending_approvals` includes only `status=pending` records;
- approval state contradictions fail closed with `approval_state_inconsistent`;
- inconsistent preview generation does not modify preview output or workspace files.

## Checks

- `python3 -m unittest tests.test_process_engine -v`
- `python3 -m unittest tests.test_shadow_adapter -v`
- `python3 -m unittest tests.test_shadow_cli -v`
- `python3 -m unittest tests.test_shadow_io -v`
- `python3 -m unittest tests.test_shadow_skill -v`
- `bash scripts/verify.sh`
- `git diff --check`

## Actual Result

- status: completed locally
- implementation:
  - process engine resolves owner decisions into `approved` or `rejected` approval records;
  - resolved records include `decision_event_id` and `decided_at`;
  - `PROCESS_STATE.pending_approval` is `null` after owner decisions;
  - approved `send_proposal` actions do not require repeated approval;
  - shadow preview fails closed with `approval_state_inconsistent` on cross-file approval contradictions.
- tests:
  - process engine approval contract tests pass;
  - shadow approval consistency tests pass;
  - full regression suite passes;
  - `scripts/verify.sh` passes.
- existing runtime workspace:
  - `lead-0001` was not manually edited;
  - current inconsistent `lead-0001` preview generation fails closed with `approval_state_inconsistent`.
- git operations:
  - commit, push, merge, PR, and deploy were not performed.

## Known Limitations

- existing `lead-0001` runtime workspace is not manually repaired by this task;
- old inconsistent preview/workspace should fail closed until regenerated from a consistent process state;
- successful pilot continuation should use a new `lead-0002` workspace;
- shadow remains sandbox-only and does not execute actions.
