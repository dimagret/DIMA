---
name: hermesops-shadow
description: Generate and review HermesOps shadow-mode previews and create explicit owner-decision events in the repository sandbox without executing actions or contacting clients.
version: 1.0.0
platforms: [linux]
metadata:
  hermes:
    category: automation
    tags: [hermesops, shadow-mode, approvals, sandbox]
---

# HermesOps Shadow Adapter Skill

Use this source only for sandbox owner preview workflows inside this
repository's `runtime/` tree.

Allowed commands:

- `PYTHONPATH=src python3 -m hermesops.cli shadow-preview --workspace runtime/process-runs/<tenant>/<lead> --output runtime/shadow-previews/<tenant>/<lead>`
- `PYTHONPATH=src python3 -m hermesops.cli owner-decision --workspace runtime/process-runs/<tenant>/<lead> --preview-dir runtime/shadow-previews/<tenant>/<lead> --decision examples/decisions/<decision>.json --output-event runtime/shadow-events/<decision>.json`
- `PYTHONPATH=src python3 -m hermesops.cli process-run --tenant-root runtime/sandbox-root/tenants/<tenant> --event runtime/shadow-events/<decision>.json --workspace runtime/process-runs/<tenant>/<lead>`

Workflow:

1. Generate the shadow preview.
2. Show the preview to the owner.
3. Require explicit owner approval before creating an owner decision.
4. Create the normalized sandbox event with `owner-decision`.
5. Apply that event with `process-run` only when the owner explicitly chooses
   that step.

Rules:

- do not execute ACTION_PLAN.
- do not send messages to clients.
- do not use direct messaging integrations.
- do not perform repository history operations.
- do not install this source.
- do not change user home configuration.
- do not use external connectivity.
- program changes are performed only through Codex.
