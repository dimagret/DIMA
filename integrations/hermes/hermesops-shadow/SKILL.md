---
name: hermesops-shadow
description: Generate and review HermesOps shadow-mode text owner console previews, confirmations, and sandbox events without executing actions or contacting clients.
version: 1.0.0
platforms: [linux]
metadata:
  hermes:
    category: automation
    tags: [hermesops, shadow-mode, approvals, sandbox]
---

# HermesOps Shadow Adapter Skill

Use this source only for sandbox owner text console workflows inside this
repository's `runtime/` tree. The flow is text-only and uses the existing
Hermes skill surface.

Allowed commands:

- `PYTHONPATH=src python3 -m hermesops.cli shadow-preview --workspace runtime/process-runs/<tenant>/<lead> --output runtime/shadow-previews/<tenant>/<lead>`
- `PYTHONPATH=src python3 -m hermesops.cli owner-select --workspace runtime/process-runs/<tenant>/<lead> --preview-dir runtime/shadow-previews/<tenant>/<lead> --option-id <opaque-option-id> --decision-id <safe-correlation-id> --occurred-at <UTC-Z> --confirmation-output-dir runtime/shadow-confirmations`
- `PYTHONPATH=src python3 -m hermesops.cli owner-confirm --workspace runtime/process-runs/<tenant>/<lead> --preview-dir runtime/shadow-previews/<tenant>/<lead> --confirmation runtime/shadow-confirmations/<confirmation_id>.json --confirmation-id <confirmation_id> --output-dir runtime/shadow-events`
- `PYTHONPATH=src python3 -m hermesops.cli process-run --tenant-root runtime/sandbox-root/tenants/<tenant> --event runtime/shadow-events/<event_id>.json --workspace runtime/process-runs/<tenant>/<lead>`

Workflow:

1. Preview: owner sends `/hermesops-shadow` with `tenant: <tenant>`,
   `lead: <lead>`, and `operation: shadow-preview-only`.
2. Show process status, brief completeness, proposal approval status, planned
   actions, risk flags, option labels, and each opaque `option_id`.
3. Select: owner sends exactly `select <option_id>`. Do not accept tenant,
   lead, event type, payload, path, shell, or arbitrary JSON in selection.
4. Selection re-reads `CALLBACK_OPTIONS.json`, re-checks the workspace snapshot,
   and shows a confirmation summary, `confirmation_id`, and
   `runtime/shadow-confirmations/<confirmation_id>.json`. Selection creates no
   event.
5. Confirm: owner sends exactly `confirm <confirmation_id>`. Any ambiguous
   confirmation fails closed.
6. Confirmation creates only the normalized sandbox event, with
   `event_id = owner-<confirmation_id>`, and shows the event hash plus
   `runtime/shadow-events/<event_id>.json`.
7. Apply: owner separately sends exactly `apply <event_id>`.
8. Apply is the only step that may call `process-run`.

Rules:

- do not execute ACTION_PLAN.
- do not send messages to clients.
- do not use direct messaging integrations or adapter calls.
- do not use separate bot credentials.
- do not perform repository history operations.
- do not perform release operations.
- do not install this source.
- do not change user home configuration.
- do not use external connectivity.
- program changes are performed only through Codex.
- do not use Claude.
- preview does not change the workspace.
- select does not create an event.
- confirm does not call `process-run`.
- apply requires the separate owner command.
- do not build identity from lead_id + option.
- do not reuse an old event filename on a new process revision.
- decision_id is only a correlation value; confirmation_id defines owner action
  identity and event_id.
