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

- status: completed;
- implementation commit: 30126bf56540a54bb5de4da9280a7e222d46db7e;
- tests: 172 passed;
- acceptance lead: lead-0002;
- independent review:
  - critical: 0;
  - major: 0;
  - minor: 0;
- pending approval before decision: verified;
- pending_approval cleared after decision: verified;
- approval record resolved: verified;
- decision_event_id and decided_at: verified;
- send_proposal requires_approval=false: verified;
- followup preview flags: verified;
- followup callback options: verified;
- duplicate owner event idempotency: verified;
- inconsistent lead-0001 fails closed: verified;
- ACTION_PLAN execution: not performed;
- client messages: not sent;
- Telegram API calls: none;
- live Hermes modified: no;
- push: not performed;
- merge: not performed;
- deploy: not performed.

## Known Limitations

- sandbox/shadow-only;
- existing inconsistent `lead-0001` is intentionally not migrated;
- actions only planned;
- no client-facing execution;
- no CRM or production integration.
