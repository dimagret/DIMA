# TASK-005

## Title

Hermes shadow mode preview and owner decision adapter

## Scope

- read-only TASK-004 workspace inspection;
- deterministic owner preview;
- Telegram-safe Markdown preview;
- dynamic callback options as data;
- stale-preview protection;
- normalized owner decision event;
- Hermes SKILL.md source;
- process locking;
- atomic preview output;
- idempotency;
- audit record.

## Out of scope

- live Hermes skill installation;
- hermes-skill installer CLI;
- Telegram API;
- callback_query handling;
- client message sending;
- action execution;
- LLM;
- CRM;
- database;
- queue;
- production.

## Public CLI

```bash
PYTHONPATH=src python3 -m hermesops.cli shadow-preview \
  --workspace runtime/process-runs/demo-service/lead-0001 \
  --output runtime/shadow-previews/demo-service/lead-0001

PYTHONPATH=src python3 -m hermesops.cli owner-decision \
  --workspace runtime/process-runs/demo-service/lead-0001 \
  --preview-dir runtime/shadow-previews/demo-service/lead-0001 \
  --decision examples/decisions/approve-proposal.json \
  --output-event runtime/shadow-events/decision-0001.json
```

## Checks

- `python3 -m unittest tests.test_shadow_adapter -v`
- `python3 -m unittest tests.test_shadow_io -v`
- `python3 -m unittest tests.test_shadow_cli -v`
- `python3 -m unittest tests.test_shadow_skill -v`
- `bash scripts/verify.sh`
- `git diff --check`

## Actual Result

- status: completed
- pending items: none
- implementation commit: 4237494bffd4e0e07009e000799602be4501e8f6
- tests: 164 passed
- independent review:
  - critical: 0
  - major: 0
  - minor: 0
- owner decision idempotency: verified
- process event idempotency: verified
- stale preview protection: verified
- dynamic followup options: verified
- atomic preview output: verified
- workspace remained unchanged: verified
- presentation sanitization: verified
- sensitive-content probes: passed
- unsafe-command probes: passed
- benign-value false-positive probes: passed
- preview_content_redacted: verified
- skill source: created but not installed
- Telegram API calls: none
- client-facing side effects: none
- network calls: none
- live Hermes modified: no
- push: not performed
- merge: not performed
- deploy: not performed

## Known Limitations

- shadow-only
- sandbox-only
- deterministic provider instead of LLM
- callbacks remain data, not Telegram handlers
- ACTION_PLAN is not executed
- client messages are not sent
- skill is not installed in live Hermes
- no CRM or database integration
