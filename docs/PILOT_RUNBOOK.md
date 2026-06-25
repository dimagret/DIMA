# Pilot Runbook

## Purpose

TASK-009A defines the kit for a later TASK-009B real business shadow pilot. The kit supports one business, ten cases, Lead-to-Proposal only, sandbox installation, shadow previews, owner text decisions, deterministic replay, metrics, and GO/NO-GO reporting.

This runbook does not authorize client sends, production changes, CRM writes, database writes, Telegram API calls, LLM integration, a new process archetype, or execution of any ACTION_PLAN.

## Steps

1. Choose exactly one business for the pilot.
2. Manually create `runtime/pilots/<pilot_id>/` only during TASK-009B. Do not commit that directory.
3. Fill intake files from the templates: business input, playbook input, baseline, data attestation, and ten cases.
4. Check `DATA_ATTESTATION`: TASK-009B must not start until `owner_confirmed` is true.
5. Prepare ten cases using the case matrix below.
6. Provision the tenant package from pilot intake.
7. Create an install plan and install only into the pilot sandbox, never live Hermes.
8. Use one process workspace per case.
9. Generate a shadow preview for each relevant state.
10. Run owner text decision as preview -> select -> confirm -> apply.
11. `ACTION_PLAN execution is forbidden`; record planned actions only.
12. Record hashes, replay evidence, duplicate event behavior, stale preview behavior, and audit artifacts.
13. If a case finds a defect, stop that case, write a blocker report, and perform no automatic bug fixes during the pilot.
14. Collect pilot metrics and complete GO/NO-GO.
15. Delete or archive pilot runtime data only after a separate owner approval.

## Pilot Case Matrix

1. Complete brief immediately.
2. Incomplete brief.
3. Unsupported service.
4. Owner approves proposal.
5. Owner rejects needs_changes.
6. Owner rejects not_a_fit.
7. Client declined.
8. First follow-up.
9. Repeated follow-up.
10. Duplicate event and stale preview.

## Side Effect Rules

client sends are forbidden. ACTION_PLAN execution is forbidden. production is forbidden. CRM, database, billing, LLM, and Telegram API usage are forbidden.

## GO/NO-GO

Technical GO, Operational GO, and Commercial GO are evaluated from pilot evidence. Commercial GO is manual evidence and must not be inferred by code.
