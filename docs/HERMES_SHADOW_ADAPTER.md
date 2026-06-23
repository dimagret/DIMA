# Hermes Shadow Adapter

The shadow adapter reads a completed TASK-004 workspace and creates an owner
preview without executing planned actions.

It has no live side effects: no client messages, no direct messaging
integration, no external model, no CRM, no database, and no live skill install.

## Preview

`shadow-preview` validates the workspace, takes a deterministic source
snapshot, and writes exactly four files atomically:

- `OWNER_PREVIEW.json`
- `OWNER_PREVIEW.md`
- `CALLBACK_OPTIONS.json`
- `SHADOW_AUDIT_LOG.jsonl`

The JSON preview contains whitelisted brief fields, a proposal summary, planned
action summaries, pending approvals, risk flags, source file hashes, and the
source snapshot hash. Markdown is text-only and marks planned actions as
`SHADOW ONLY - NOT EXECUTED`.

The preview is a presentation boundary. The adapter reads the raw TASK-004
workspace, computes source file hashes and `source_snapshot_sha256` from the raw
files, then builds a presentation model. Sensitive-looking values and strict
unsafe command-like values are redacted in the presentation model before
`OWNER_PREVIEW.json` is serialized. `OWNER_PREVIEW.md` is generated only from
that sanitized JSON model, with Markdown escaping applied after redaction.

Redaction uses neutral placeholders:

- `[REDACTED_SENSITIVE_CONTENT]`
- `[REDACTED_UNSAFE_CONTENT]`

If any value is redacted, `OWNER_PREVIEW.risk_flags` includes
`preview_content_redacted`. The raw workspace files are not edited, and the
source snapshot remains tied to the original raw files.

This sanitizer is not a full DLP system. It covers the TASK-005 presentation
surface for synthetic token-like values, explicit secret labels, private-key
markers, JWT-like values, and strict command patterns such as `rm -rf`,
`curl ... | bash`, `wget ... | sh`, shell command substitution, and PowerShell.
It intentionally avoids broad substring matching: for example, `curling`, a
plain URL, a normal phone number, a normal price, or an ordinary number is not
redacted. Real secrets should not be written to the process workspace in the
first place.

Callback options are data derived from current state. Terminal states produce no
options. Awaiting approval exposes approval and rejection options. Follow-up
exposes follow-up or declined options.

## Owner Decision

`owner-decision` requires an explicit decision document tied to the immutable
preview snapshot. The adapter rereads the workspace under the same process lock,
recomputes the source snapshot, verifies the preview and decision, then writes
one normalized TASK-004 event.

Mapping:

- `approve` -> `owner_approved`
- `reject_needs_changes` -> `owner_rejected` with `needs_changes`
- `reject_not_a_fit` -> `owner_rejected` with `not_a_fit`
- `mark_client_declined` -> `client_declined`
- `trigger_followup_due` -> `followup_due`

If the workspace changed after preview generation, the decision is rejected as
`stale_preview`.

## Idempotency and Locking

Preview output is deterministic and repeat generation over the same workspace is
byte-identical. Decision event output is atomic; identical repeated writes are
ignored, while different bytes at the same path are rejected as a conflict.

Both commands use the TASK-004 process lock:
`<workspace-parent>/.locks/<workspace-name>.lock`.

## Skill Source

`integrations/hermes/hermesops-shadow/SKILL.md` is source only. TASK-005 does
not install it into live Hermes and does not call any direct messaging API.
