# TASK-004

## Title

Lead-to-Proposal sandbox process engine

## Scope

- installed sandbox tenant;
- one process instance per workspace;
- normalized events;
- deterministic state machine;
- brief collection;
- deterministic proposal provider;
- approval requests;
- follow-up decisions;
- audit log;
- event idempotency;
- process-level locking;
- atomic snapshot writes.

## Out Of Scope

- live Hermes;
- Telegram;
- OpenAI or another LLM;
- CRM;
- API server;
- database;
- queue;
- scheduler;
- real messages;
- production;
- second process archetype;
- multi-lead workspace;
- real action-plan execution.

## Public CLI

```bash
PYTHONPATH=src python3 -m hermesops.cli process-run \
  --tenant-root runtime/sandbox-root/tenants/demo-service \
  --event examples/events/new-lead.json \
  --workspace runtime/process-runs/demo-service/lead-0001
```

## Process Contract

- One workspace represents exactly one process instance and one lead.
- If `PROCESS_STATE.json` is absent, only `event_type = new_request` is allowed.
- If `PROCESS_STATE.json` exists, event `tenant_id`, `lead_id`, and process type
  must match the snapshot.
- Identity mismatch is a controlled `process_identity_mismatch` error.
- Tenant root must be an installed TASK-003 sandbox tenant with exactly:
  `SOUL.md`, `AGENTS.md`, `BUSINESS_PROFILE.json`, `PLAYBOOK.json`,
  `INSTALL_MANIFEST.json`, `INSTALL_RECEIPT.json`.
- Events are sandbox JSON objects only, use UTC `occurred_at` with `Z`, reject
  secret-like keys, and reject executable keys.
- Duplicate event id with the same canonical hash is ignored without changing
  any output byte.
- Duplicate event id with a different canonical hash is `event_id_conflict`.
- Persisted states are `qualification`, `collecting_brief`,
  `awaiting_approval`, `followup`, `completed`, and `lost`.
- `intake` and `proposal_draft` are transient audit stages only.
- Terminal states reject mutating events with `terminal_state`.
- Actions and approval requests are planned sandbox records only.

## Output Contract

Each workspace contains exactly:

- `PROCESS_STATE.json`;
- `ACTION_PLAN.json`;
- `APPROVAL_REQUESTS.json`;
- `AUDIT_LOG.jsonl`.

Snapshots are written atomically through sibling staging directories under a
process-level non-blocking `fcntl.flock` lock at:

`<workspace-parent>/.locks/<workspace-name>.lock`

## Checks

- `python3 -m unittest tests.test_process_engine -v`
- `python3 -m unittest tests.test_process_io -v`
- `python3 -m unittest tests.test_process_cli -v`
- `bash scripts/verify.sh`
- `git diff --check`

## Actual Result

pending
