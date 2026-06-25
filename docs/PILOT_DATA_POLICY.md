# Pilot Data Policy

## Runtime Only

Real or anonymized business pilot data lives only in `runtime/pilots/<pilot_id>/` during TASK-009B. That path is ignored by Git. No pilot runtime files, empty directories, examples, or templates are committed under `runtime/pilots/`.

## Git Boundary

Git may contain only empty templates, documentation, schemas, and fully synthetic examples. It must not contain real names, phone numbers, emails, addresses, contracts, confidential prices, credentials, tokens, auth data, or API material.

## Ingestion

Data must be anonymized before ingestion. The owner must complete `DATA_ATTESTATION` and set `owner_confirmed` to true before TASK-009B starts.

## Pilot Safety

client sends are forbidden. ACTION_PLAN execution is forbidden. production is forbidden. Live `~/.hermes` and `~/.codex` are not modified.

If the pilot reveals a defect, there are no automatic bug fixes during the pilot. The case stops, a blocker report is written, and a separate targeted bug task is proposed.
