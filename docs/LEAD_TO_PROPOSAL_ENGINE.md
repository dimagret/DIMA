# Lead-to-Proposal Engine

TASK-004 adds a sandbox-only deterministic process engine. One workspace is one
process instance and one lead:

`runtime/process-runs/<tenant_id>/<lead_id>`

The public CLI accepts one normalized external event per run.

## Event Schema

Events are JSON objects with schema version, event id, event type, UTC
`occurred_at`, sandbox source, tenant id, lead id, and object payload. Supported
event types are `new_request`, `client_answer`, `owner_approved`,
`owner_rejected`, `client_declined`, and `followup_due`.

Secret-like keys and executable keys are rejected recursively. Event strings are
treated only as data and are never executed.

## States

Persisted states are `qualification`, `collecting_brief`, `awaiting_approval`,
`followup`, `completed`, and `lost`. The internal `intake` and `proposal_draft`
stages are transient and appear only in audit records.

| From | Event | Result |
| --- | --- | --- |
| none | new_request | qualification, collecting_brief, or awaiting_approval |
| collecting_brief | client_answer | collecting_brief or awaiting_approval |
| qualification | client_answer | qualification, collecting_brief, or awaiting_approval |
| awaiting_approval | owner_approved | followup |
| awaiting_approval | owner_rejected | collecting_brief or lost |
| followup | client_answer | completed, collecting_brief, or followup |
| followup | followup_due | followup or lost |
| active | client_declined | lost |

Terminal states reject further mutating events.

## Idempotency

`PROCESS_STATE.json` stores processed event ids and canonical event SHA-256
hashes. A duplicate event with the same hash returns
`duplicate_event_ignored` without changing any output byte. A duplicate id with
a different hash is `event_id_conflict`.

## Provider Boundary

The only TASK-004 provider is `DeterministicSandboxProvider`. It uses no network,
no OpenAI, no Hermes model call, no randomness, and no current system time.

## Outputs

Each workspace contains exactly `PROCESS_STATE.json`, `ACTION_PLAN.json`,
`APPROVAL_REQUESTS.json`, and `AUDIT_LOG.jsonl`. Action plans are planned
sandbox records and are not executed. Approval requests are sandbox records.

Audit records are canonical JSON lines, one per accepted non-duplicate event,
using the event `occurred_at`.

## Safety

Tenant roots, event paths, and workspaces are relative repository paths. The
engine rejects traversal, symlinks, extra files, hidden files, and directories.
Tenant integrity is verified against the TASK-003 install receipt and file
hashes before event reduction.

Each run uses a non-blocking `fcntl.flock` process lock outside the workspace:

`<workspace-parent>/.locks/<workspace-name>.lock`

Snapshots are written atomically through sibling staging directories. Existing
workspaces are swapped through a backup directory and restored on failure.

TASK-004 has no live Hermes, Telegram, CRM, database, queue, scheduler, network,
or external side effects.
