# ADR-008: Text Owner Console

## Status

Accepted for TASK-007A.

## Context

The TASK-007 spike found no public custom callback registry in the current Hermes Telegram adapter. Patching Hermes Gateway core or relying on custom inline callbacks inside Hermes v0.17.0 would couple HermesOps to live Hermes internals.

## Decision

1. The current Hermes Telegram adapter has no public custom callback registry.
2. Hermes Gateway core is not patched.
3. TASK-007A uses a text flow through the existing Hermes skill.
4. The owner selects only an opaque `option_id`.
5. `tenant_id`, `lead_id`, `event_type`, and payload are not accepted from the owner.
6. The server re-reads `CALLBACK_OPTIONS.json` and the process workspace.
7. The decision requires a separate text confirmation.
8. Only a normalized sandbox event is created.
9. `process-run` requires the next separate approval.
10. TASK-007B may implement buttons through a separate isolated adapter.

## Consequences

- TASK-007A remains sandbox-only and text-only.
- Owner text can select and confirm, but cannot inject process identity or payload.
- Inline buttons are deferred to TASK-007B.
