# ADR-009: First Real Shadow Pilot Kit

## Status

Accepted for TASK-009A.

## Context

HermesOps needs a first real business shadow pilot, but the preparation step must not ingest business data, run cases, change core process code, or modify live Hermes. The current platform already has a Lead-to-Proposal process, tenant provisioning, owner text decisions, and shadow previews.

## Decision

TASK-009 is split:

- TASK-009A creates the pilot kit: templates, data policy, runbook, scorecard, GO/NO-GO contract, validation tests, and runtime isolation.
- TASK-009B performs the actual shadow pilot using data stored only under ignored `runtime/pilots/<pilot_id>/`.

The kit uses the existing `lead_to_proposal` playbook contract. It does not add a process archetype, API, database, CRM, queue, LLM integration, Telegram API flow, or Gateway change.

## Consequences

Pilot data remains runtime-only. client sends are forbidden. ACTION_PLAN execution is forbidden. production is forbidden. There are no automatic bug fixes during the pilot; defects become blocker reports and separate targeted tasks.

GO/NO-GO has Technical GO, Operational GO, and Commercial GO. Commercial GO is manual evidence and Commercial GO is not computed by code.
